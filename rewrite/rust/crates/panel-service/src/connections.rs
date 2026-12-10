//! Administrator-only status for one user's local Xray connections.
use super::{auth_error, cookie, mutation_error, now, App, CoreOptions, MutationError};
use axum::{
    extract::{Path, State},
    http::HeaderMap,
    response::{IntoResponse, Response},
    Json,
};
use serde_json::{json, Value};
use std::collections::BTreeMap;
use xcli_panel_auth::AuthError;
use xcli_panel_controller::user_email;
use xcli_panel_users::StoreError;
use xcli_panel_xray::{online_sources, ProcessIdentity};
use zeroize::Zeroizing;

const TRUSTED_SOURCE_HEADER: &str = "X-XCLI-Verified-Peer";

fn observed_tags(config: &Value, tags: &[String]) -> Vec<String> {
    let Some(inbounds) = config["inbounds"].as_array() else { return Vec::new() };
    tags.iter()
        .filter(|tag| {
            let physical = if tag.ends_with("-hy2") {
                "hysteria2"
            } else {
                tag.as_str()
            };
            inbounds.iter().any(|inbound| {
                if inbound["tag"] != physical {
                    return false;
                }
                let stream = &inbound["streamSettings"];
                if matches!(physical, "hysteria2" | "hysteria2-brutal") {
                    return inbound["protocol"] == "hysteria";
                }
                if physical == "reality" {
                    return stream["security"] == "reality";
                }
                stream["network"] == "ws"
                    && matches!(inbound["listen"].as_str(), Some("127.0.0.1" | "::1"))
                    && stream["sockopt"]["trustedXForwardedFor"] == json!([TRUSTED_SOURCE_HEADER])
            })
        })
        .cloned()
        .collect()
}

async fn sample(
    core: Option<&CoreOptions>,
    id: &str,
    uuid: &str,
    external_only: bool,
    timestamp: i64,
) -> Value {
    let unavailable = || json!({"status":"unavailable","sources":[],"unobserved_transports":[]});
    let Some(core) = core else { return unavailable() };
    let Ok(identity) = ProcessIdentity::new(&core.binary, &core.pid_file) else {
        return unavailable();
    };
    let Ok((generation, bytes)) = identity.configuration() else { return unavailable() };
    let Ok(config) = serde_json::from_slice::<Value>(&bytes) else { return unavailable() };
    if config["policy"]["levels"]["0"]["statsUserOnline"] != true {
        return json!({"status":"disabled","sources":[],"unobserved_transports":[]});
    }

    let allowed: Vec<_> = core
        .tags
        .iter()
        .filter(|tag| !external_only || tag.starts_with("residential-"))
        .cloned()
        .collect();
    let tags = observed_tags(&config, &allowed);
    let unobserved: Vec<_> = allowed.iter().filter(|tag| !tags.contains(tag)).collect();
    let Ok(names) = tags.iter().map(|tag| {
        user_email(id, uuid, tag).map(|email| (format!("user>>>{email}>>>online"), tag.clone()))
    }).collect::<Result<BTreeMap<_,_>, _>>() else { return unavailable() };
    let Ok(sources) = online_sources(&core.api, names).await else { return unavailable() };
    if identity.generation().ok().as_deref() != Some(generation.as_str()) {
        return unavailable();
    }
    let sources: Vec<_> = sources.into_iter()
        .filter(|entry| (1..=timestamp.saturating_add(60)).contains(&entry.last_seen))
        .map(|entry| json!({"transport":entry.transport,"ip":entry.ip.to_string(),"last_seen":entry.last_seen}))
        .collect();
    json!({"status":"available","sources":sources,"unobserved_transports":unobserved})
}

pub(super) async fn user_connections(
    State(app): State<App>,
    Path(id): Path<String>,
    headers: HeaderMap,
) -> Response {
    let cookie = Zeroizing::new(cookie(&headers));
    let reader = app.clone();
    let details = tokio::task::spawn_blocking(move || {
        let _mutation = reader
            .mutation
            .lock()
            .map_err(|_| MutationError::Auth(AuthError::Unavailable))?;
        let auth = reader
            .auth
            .lock()
            .map_err(|_| MutationError::Auth(AuthError::Unavailable))?;
        let stamp = now().map_err(MutationError::Auth)?;
        auth.session(&cookie, None, stamp)
            .map_err(MutationError::Auth)?;
        let users = reader
            .users
            .lock()
            .map_err(|_| MutationError::Store(StoreError::Unavailable))?;
        let (uuid, external_only) = users
            .connection_identity(&id)
            .map_err(MutationError::Store)?;
        let activity = users
            .activity_for_user(&id, stamp)
            .map_err(MutationError::Store)?;
        Ok::<_, MutationError>((stamp, id, Zeroizing::new(uuid), external_only, activity))
    })
    .await;
    let (stamp, id, uuid, external_only, activity) = match details {
        Ok(Ok(details)) => details,
        Ok(Err(error)) => return mutation_error(error),
        Err(_) => return auth_error(AuthError::Unavailable),
    };
    let online = sample(app.core.as_ref(), &id, &uuid, external_only, stamp).await;
    Json(json!({"scope":"local","sampled_at":stamp,"online":online,"activity":activity}))
        .into_response()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reports_only_websocket_with_managed_source_header() {
        let config = json!({"inbounds":[
            {"tag":"websocket","listen":"127.0.0.1","streamSettings":{"network":"ws"}},
            {"tag":"residential-41","listen":"127.0.0.1","streamSettings":{"network":"ws",
             "sockopt":{"trustedXForwardedFor":["X-XCLI-Verified-Peer"]}}},
            {"tag":"hysteria2","protocol":"hysteria"},
            {"tag":"reality","streamSettings":{"security":"reality"}}
        ]});
        let tags = [
            "websocket",
            "residential-41",
            "residential-41-hy2",
            "hysteria2",
            "reality",
        ]
        .map(str::to_owned);
        assert_eq!(observed_tags(&config, &tags), &tags[1..]);
    }
}
