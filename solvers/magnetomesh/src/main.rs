//! CLI for magnetomesh: reads a Model JSON (or MeshRequest with `--artifact`)
//! and writes the resulting mesh JSON.

use std::fs;
use std::io::{self, Read, Write};
use std::process::ExitCode;

fn main() -> ExitCode {
    if let Err(err) = run() {
        eprintln!("magnetomesh: {err}");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}

fn run() -> Result<(), String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut input: Option<String> = None;
    let mut output: Option<String> = None;
    let mut artifact_mode = false;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "-o" | "--output" => {
                i += 1;
                output = Some(
                    args.get(i)
                        .ok_or("-o requires an output path")?
                        .clone(),
                );
            }
            "--artifact" => {
                artifact_mode = true;
            }
            "-h" | "--help" => {
                println!(
                    "usage: magnetomesh [--artifact] [model.json] [-o mesh.json]\n\
                     Reads a planar model (or MeshRequest with --artifact) and writes JSON."
                );
                return Ok(());
            }
            other if !other.starts_with('-') && input.is_none() => {
                input = Some(other.to_string());
            }
            other => return Err(format!("unexpected argument '{other}'")),
        }
        i += 1;
    }

    let raw = match input {
        Some(path) => fs::read(&path).map_err(|e| format!("{path}: {e}"))?,
        None => {
            let mut buf = Vec::new();
            io::stdin()
                .read_to_end(&mut buf)
                .map_err(|e| format!("stdin: {e}"))?;
            buf
        }
    };

    let bytes = if artifact_mode {
        let req: magnetomesh::artifact::MeshRequest =
            serde_json::from_slice(&raw).map_err(|e| format!("invalid mesh request JSON: {e}"))?;
        let built = magnetomesh::artifact::build_artifact(req)?;
        let resp = built.into_response()?;
        serde_json::to_vec(&resp).map_err(|e| format!("serialize: {e}"))?
    } else {
        let model: magnetomesh::model::Model =
            serde_json::from_slice(&raw).map_err(|e| format!("invalid model JSON: {e}"))?;
        let mesh = magnetomesh::generate(&model)?;
        serde_json::to_vec(&mesh).map_err(|e| format!("serialize: {e}"))?
    };

    match output {
        Some(path) => fs::write(&path, &bytes).map_err(|e| format!("{path}: {e}"))?,
        None => {
            let mut out = io::stdout().lock();
            out.write_all(&bytes).map_err(|e| format!("stdout: {e}"))?;
        }
    }
    Ok(())
}
