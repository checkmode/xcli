//! Experimental bounded self-test runner, not a production daemon.
use crate::report::{Dns, Observation, Outcome};
use crate::{requests, udp, Config, Invalid, SocksAuth};
use std::io::{Read, Write};
use std::net::{Ipv4Addr, TcpListener, TcpStream};
use std::os::unix::fs::MetadataExt;
#[cfg(target_os = "linux")]
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::time::{Duration, Instant};
use zeroize::Zeroizing;

trait Probes: Sync {
    fn check(&self, port: u16, auth: &SocksAuth, expected: Ipv4Addr, residential: bool) -> Outcome;
}
struct PublicProbes<'a> {
    stop: &'a AtomicBool,
}
impl Probes for PublicProbes<'_> {
    fn check(&self, port: u16, auth: &SocksAuth, expected: Ipv4Addr, residential: bool) -> Outcome {
        let https = requests::https(port, auth, expected);
        // The cancelled cycle is discarded; do not start a second network request.
        if self.stop.load(Ordering::Acquire) {
            return Outcome::ClientUnavailable;
        }
        let dns = if residential {
            requests::doh(port, auth)
        } else {
            udp::dns(port, auth).map_or(Dns::Failed, Dns::Ok)
        };
        Outcome::Measured { https, dns }
    }
}
struct Process {
    child: Child,
    reaped: bool,
}
impl Process {
    fn exited(&mut self) -> Result<bool, Invalid> {
        if self.child.try_wait().map_err(|_| Invalid)?.is_some() {
            self.reaped = true;
            Ok(true)
        } else {
            Ok(false)
        }
    }
}
impl Drop for Process {
    fn drop(&mut self) {
        if !self.reaped {
            let _ = self.child.kill();
            let _ = self.child.wait();
        }
    }
}
fn trusted_binary(path: &Path) -> Result<PathBuf, Invalid> {
    if !path.is_absolute() {
        return Err(Invalid);
    }
    for (index, item) in path.ancestors().enumerate() {
        let meta = std::fs::symlink_metadata(item).map_err(|_| Invalid)?;
        let link = meta.file_type().is_symlink();
        if meta.uid() != 0
            || !link && meta.mode() & 0o022 != 0
            || index == 0 && !(meta.is_file() || link)
            || index != 0 && !(meta.is_dir() || link)
        {
            return Err(Invalid);
        }
    }
    let path = std::fs::canonicalize(path).map_err(|_| Invalid)?;
    for (index, item) in path.ancestors().enumerate() {
        let meta = std::fs::symlink_metadata(item).map_err(|_| Invalid)?;
        if meta.uid() != 0
            || meta.mode() & 0o022 != 0
            || index == 0 && (!meta.is_file() || meta.nlink() != 1)
            || index != 0 && !meta.is_dir()
        {
            return Err(Invalid);
        }
    }
    Ok(path)
}
// A slow exit must not keep the other three workers idle. Results are
// indexed by configuration order, independent of completion order.
const MAX_CLIENTS: usize = 4;

fn schedule<T: Send>(
    count: usize,
    stop: &AtomicBool,
    check: impl Fn(usize) -> T + Sync,
) -> Result<Vec<T>, Invalid> {
    if stop.load(Ordering::Acquire) {
        return Err(Invalid);
    }
    let next = AtomicUsize::new(0);
    let mut results: Vec<Option<T>> = (0..count).map(|_| None).collect();
    std::thread::scope(|scope| {
        let mut workers = Vec::new();
        for _ in 0..count.min(MAX_CLIENTS) {
            workers.push(
                std::thread::Builder::new()
                    .spawn_scoped(scope, || {
                        let mut finished = Vec::new();
                        while !stop.load(Ordering::Acquire) {
                            let index = next.fetch_add(1, Ordering::Relaxed);
                            if index >= count {
                                break;
                            }
                            finished.push((index, check(index)));
                        }
                        finished
                    })
                    .map_err(|_| Invalid)?,
            );
        }
        let mut failed = false;
        for worker in workers {
            match worker.join() {
                Ok(items) => {
                    for (index, value) in items {
                        results[index] = Some(value);
                    }
                }
                Err(_) => failed = true,
            }
        }
        if failed || stop.load(Ordering::Acquire) {
            return Err(Invalid);
        }
        results.into_iter().map(|v| v.ok_or(Invalid)).collect()
    })
}

pub struct Runner {
    xray: PathBuf,
}
impl Runner {
    /// The installed binary is fixed and root-owned. The daemon itself must
    /// run as an unprivileged, resource-limited account.
    pub fn production() -> Result<Self, Invalid> {
        if unsafe { libc::geteuid() } == 0 {
            return Err(Invalid);
        }
        Ok(Self {
            xray: trusted_binary(Path::new("/usr/local/lib/xcli/xray"))?,
        })
    }
    pub fn run_once(
        &self,
        config: &Config,
        stop: &AtomicBool,
    ) -> Result<Vec<Observation>, Invalid> {
        self.run_with(config, stop, &PublicProbes { stop })
    }
    fn run_with(
        &self,
        config: &Config,
        stop: &AtomicBool,
        probes: &dyn Probes,
    ) -> Result<Vec<Observation>, Invalid> {
        schedule(config.kinds().len(), stop, |index| {
            let kind = &config.kinds()[index];
            let outcome = self
                .one(config, kind, probes, stop)
                .unwrap_or(Outcome::ClientUnavailable);
            Observation {
                kind: kind.clone(),
                outcome,
                finished_at: std::time::SystemTime::now()
                    .duration_since(std::time::UNIX_EPOCH)
                    .ok()
                    .and_then(|value| i64::try_from(value.as_secs()).ok()),
            }
        })
    }
    fn one(
        &self,
        config: &Config,
        kind: &str,
        probes: &dyn Probes,
        stop: &AtomicBool,
    ) -> Result<Outcome, Invalid> {
        let listener = TcpListener::bind((Ipv4Addr::LOCALHOST, 0)).map_err(|_| Invalid)?;
        let port = listener.local_addr().map_err(|_| Invalid)?.port();
        drop(listener);
        let auth = SocksAuth::random()?;
        let settings = config.client_secured(kind, port, &auth)?;
        let data = Zeroizing::new(serde_json::to_vec(settings.as_value()).map_err(|_| Invalid)?);
        if stop.load(Ordering::Acquire) {
            return Err(Invalid);
        }
        let mut command = Command::new(&self.xray);
        command
            .args(["run", "-config", "stdin:"])
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .env_clear()
            .env("PATH", "/usr/bin:/bin")
            .env("HOME", "/nonexistent")
            .env("GOMAXPROCS", "2");
        #[cfg(target_os = "linux")]
        {
            let parent = unsafe { libc::getpid() };
            // SAFETY: only async-signal-safe system calls are used after fork.
            unsafe {
                command.pre_exec(move || {
                    if libc::prctl(libc::PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0
                        || libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGKILL) != 0
                        || libc::getppid() != parent
                    {
                        return Err(std::io::Error::last_os_error());
                    }
                    Ok(())
                });
            }
        }
        let mut child = Process {
            child: command.spawn().map_err(|_| Invalid)?,
            reaped: false,
        };
        child
            .child
            .stdin
            .take()
            .ok_or(Invalid)?
            .write_all(&data)
            .map_err(|_| Invalid)?;
        let deadline = Instant::now() + Duration::from_secs(5);
        // Fast startup should not pay a fixed 40 ms on every client.
        // Cap retries at the previous polling interval for slow starts.
        let mut delay = Duration::from_millis(8);
        while !authenticated(port, &auth) {
            if stop.load(Ordering::Acquire) || child.exited()? || Instant::now() >= deadline {
                return Err(Invalid);
            }
            std::thread::sleep(delay.min(deadline.saturating_duration_since(Instant::now())));
            delay = (delay * 2).min(Duration::from_millis(40));
        }
        if stop.load(Ordering::Acquire) {
            return Err(Invalid);
        }
        Ok(probes.check(
            port,
            &auth,
            config.expected_exit(kind)?,
            config.residential(kind),
        ))
    }
}
fn authenticated(port: u16, auth: &SocksAuth) -> bool {
    let Ok(mut stream) = TcpStream::connect_timeout(
        &(Ipv4Addr::LOCALHOST, port).into(),
        Duration::from_millis(200),
    ) else {
        return false;
    };
    if stream
        .set_read_timeout(Some(Duration::from_millis(200)))
        .is_err()
        || stream
            .set_write_timeout(Some(Duration::from_millis(200)))
            .is_err()
    {
        return false;
    }
    if stream.write_all(&[5, 1, 2]).is_err() {
        return false;
    }
    let mut response = [0u8; 2];
    if stream.read_exact(&mut response).is_err() || response != [5, 2] {
        return false;
    }
    let user = auth.username.as_bytes();
    let password = auth.password.as_bytes();
    if user.is_empty() || user.len() > 255 || password.is_empty() || password.len() > 255 {
        return false;
    }
    let mut data = Zeroizing::new(Vec::with_capacity(user.len() + password.len() + 3));
    data.extend_from_slice(&[1, user.len() as u8]);
    data.extend_from_slice(user);
    data.push(password.len() as u8);
    data.extend_from_slice(password);
    stream.write_all(&data).is_ok()
        && stream.read_exact(&mut response).is_ok()
        && response == [1, 0]
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::report::{Dns, Https};
    use serde_json::json;
    use std::sync::{atomic::AtomicUsize, Mutex};
    #[test]
    fn slow_probe_does_not_block_next_group_and_order_is_stable() {
        let stop = AtomicBool::new(false);
        let (tx, rx) = std::sync::mpsc::channel();
        let rx = Mutex::new(rx);
        let calls = [const { AtomicUsize::new(0) }; 15];
        let result = schedule(calls.len(), &stop, |i| {
            calls[i].fetch_add(1, Ordering::Relaxed);
            if i == 0 {
                rx.lock()
                    .unwrap()
                    .recv_timeout(Duration::from_secs(3))
                    .unwrap();
            } else if i == 4 {
                tx.send(()).unwrap();
            }
            i
        })
        .unwrap();
        assert_eq!(result, (0..calls.len()).collect::<Vec<_>>());
        assert!(calls.iter().all(|n| n.load(Ordering::Relaxed) == 1));
    }

    #[test]
    fn cancelled_round_discards_partial_observations() {
        let stop = AtomicBool::new(false);
        let calls = AtomicUsize::new(0);
        let result = schedule(45, &stop, |_| {
            calls.fetch_add(1, Ordering::Relaxed);
            stop.store(true, Ordering::Release);
        });
        assert!(result.is_err());
        assert!((1..=MAX_CLIENTS).contains(&calls.load(Ordering::Relaxed)));
    }

    #[test]
    fn worker_panic_fails_round_without_losing_other_workers() {
        let stop = AtomicBool::new(false);
        let result = schedule(10, &stop, |i| assert_ne!(i, 3));
        assert!(result.is_err());
        assert_eq!(schedule(1, &stop, |_| 42).unwrap(), vec![42]);
    }

    struct FakeProbes {
        active: AtomicUsize,
        peak: AtomicUsize,
        ports: Mutex<Vec<u16>>,
    }
    impl Probes for FakeProbes {
        fn check(&self, port: u16, auth: &SocksAuth, expected: Ipv4Addr, _: bool) -> Outcome {
            assert!(authenticated(port, auth));
            assert!([Ipv4Addr::new(8, 8, 8, 8), Ipv4Addr::new(1, 1, 1, 1)].contains(&expected));
            self.ports.lock().unwrap().push(port);
            let active = self.active.fetch_add(1, Ordering::AcqRel) + 1;
            self.peak.fetch_max(active, Ordering::AcqRel);
            std::thread::sleep(Duration::from_millis(100));
            self.active.fetch_sub(1, Ordering::AcqRel);
            Outcome::Measured {
                https: Https::Ok(1),
                dns: Dns::Ok(2),
            }
        }
    }
    #[test]
    fn real_xray_runner_bounds_concurrency_authenticates_and_reaps_children() {
        let Ok(xray) = std::env::var("XCLI_TEST_XRAY") else {
            return;
        };
        let key = Command::new(&xray).arg("x25519").output().unwrap();
        assert!(key.status.success());
        let text = String::from_utf8(key.stdout).unwrap();
        let public = text
            .lines()
            .filter_map(|line| line.split_once(':'))
            .find(|(name, _)| ["Password (PublicKey)", "Password", "PublicKey"].contains(name))
            .map(|(_, value)| value.trim())
            .unwrap();
        let exits: Vec<_> = (27..33)
            .map(|number| {
                json!({"tag":format!("residential-{number:02}"),"exit_ip":"1.1.1.1",
            "ws_path":format!("/connect/fixture/residential-{number:02}")})
            })
            .collect();
        let settings = json!({"domain":"panel.example.com","public_ip":"8.8.8.8","reality_sni":"example.com",
            "reality_public":public,"short_id":"0123456789abcdef","uuid":"11111111-2222-3333-4444-555555555555",
            "ws_path":"/connect/fixture","residential_exits":exits});
        let config = Config::parse(&serde_json::to_vec(&settings).unwrap()).unwrap();
        let runner = Runner { xray: xray.into() };
        let stop = AtomicBool::new(false);
        let probes = FakeProbes {
            active: AtomicUsize::new(0),
            peak: AtomicUsize::new(0),
            ports: Mutex::new(Vec::new()),
        };
        let result = runner.run_with(&config, &stop, &probes).unwrap();
        assert_eq!(result.len(), 8);
        assert!(result.iter().all(|item| matches!(
            item.outcome,
            Outcome::Measured {
                https: Https::Ok(_),
                dns: Dns::Ok(_)
            }
        )));
        assert!((2..=4).contains(&probes.peak.load(Ordering::Acquire)));
        assert!(probes
            .ports
            .lock()
            .unwrap()
            .iter()
            .all(|port| TcpStream::connect((Ipv4Addr::LOCALHOST, *port)).is_err()));
        stop.store(true, Ordering::Release);
        assert!(runner.run_with(&config, &stop, &probes).is_err());
        stop.store(false, Ordering::Release);
        let missing = Runner {
            xray: PathBuf::from("/nonexistent/xcli-test-xray"),
        };
        let failed = missing.run_with(&config, &stop, &probes).unwrap();
        assert!(failed
            .iter()
            .all(|item| matches!(item.outcome, Outcome::ClientUnavailable)));
    }
}
