// Cache host information separately from hardware in imported results.
use serde_json::{json, Value};
use std::sync::OnceLock;

pub fn host() -> &'static Value {
    static HOST: OnceLock<Value> = OnceLock::new();
    HOST.get_or_init(read_host)
}

#[cfg(not(target_os = "linux"))]
fn read_host() -> Value {
    json!({})
}

#[cfg(target_os = "linux")]
fn read_host() -> Value {
    use std::{fs, process::Command};

    let field = |path: &str, key: &str, separator: char| {
        fs::read_to_string(path).ok()?.lines().find_map(|line| {
            let (name, value) = line.split_once(separator)?;
            (name.trim() == key).then(|| value.trim().trim_matches('"').to_string())
        })
    };
    let memory = field("/proc/meminfo", "MemTotal", ':')
        .and_then(|s| s.split_whitespace().next()?.parse::<u64>().ok());
    let gpu = Command::new("lspci").output().ok().and_then(|out| {
        String::from_utf8_lossy(&out.stdout)
            .lines()
            .find_map(|line| {
                let (kind, model) = line.split_once(": ")?;
                (kind.contains("VGA") || kind.contains("3D controller")).then(|| {
                    model
                        .split_once('[')
                        .and_then(|(_, s)| s.split_once(']'))
                        .map_or(model, |(name, _)| name)
                        .to_owned()
                })
            })
    });
    json!({
        "CPU Model": field("/proc/cpuinfo", "model name", ':'),
        "GPU Model": gpu,
        "System Memory (MB)": memory.map(|kb| kb / 1024),
        "OS Name": field("/etc/os-release", "PRETTY_NAME", '=').unwrap_or_else(|| "Linux".into())
    })
}
