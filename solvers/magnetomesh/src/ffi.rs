//! Thread-safe C ABI for zero-overhead in-process Python integration (`ctypes`).
//!
//! Eliminates subprocess startup, temporary files, and Gmsh global API locks.
//! Callers pass a UTF-8 JSON buffer and receive an owned UTF-8 JSON buffer that
//! must be freed with `magnetomesh_free_buffer`. A panic comes back as an error
//! too: unwinding out of an `extern "C"` function would end the host process.

use std::any::Any;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::slice;

use crate::artifact::{build_artifact, MeshRequest};
use crate::model::Model;

fn write_owned_bytes(bytes: Vec<u8>, out_ptr: *mut *mut u8, out_len: *mut usize) {
    let boxed = bytes.into_boxed_slice();
    let len = boxed.len();
    let ptr = Box::into_raw(boxed) as *mut u8;
    unsafe {
        *out_ptr = ptr;
        *out_len = len;
    }
}

fn write_error(msg: String, err_ptr: *mut *mut u8, err_len: *mut usize) -> i32 {
    if !err_ptr.is_null() && !err_len.is_null() {
        write_owned_bytes(msg.into_bytes(), err_ptr, err_len);
    }
    1
}

fn panic_message(payload: Box<dyn Any + Send>) -> String {
    let text = payload
        .downcast_ref::<String>()
        .map(String::as_str)
        .or_else(|| payload.downcast_ref::<&str>().copied())
        .unwrap_or("no message");
    format!("MagnetoMesh stopped on an internal error: {text}")
}

/// Run one request on a JSON buffer and hand back its answer or its error.
unsafe fn respond(
    req_ptr: *const u8,
    req_len: usize,
    out_ptr: *mut *mut u8,
    out_len: *mut usize,
    err_ptr: *mut *mut u8,
    err_len: *mut usize,
    run: impl FnOnce(&[u8]) -> Result<Vec<u8>, String>,
) -> i32 {
    if req_ptr.is_null() || out_ptr.is_null() || out_len.is_null() {
        return write_error("null pointer argument".to_string(), err_ptr, err_len);
    }
    let input = slice::from_raw_parts(req_ptr, req_len);
    // Nothing the closure touches outlives a panic: it reads the input and owns the rest.
    match catch_unwind(AssertUnwindSafe(|| run(input))) {
        Ok(Ok(bytes)) => {
            write_owned_bytes(bytes, out_ptr, out_len);
            0
        }
        Ok(Err(e)) => write_error(e, err_ptr, err_len),
        Err(payload) => write_error(panic_message(payload), err_ptr, err_len),
    }
}

/// Generate a raw `MeshOut` JSON from a `Model` JSON payload.
/// Returns 0 on success, non-zero on error.
#[no_mangle]
pub unsafe extern "C" fn magnetomesh_generate_json(
    req_ptr: *const u8,
    req_len: usize,
    out_ptr: *mut *mut u8,
    out_len: *mut usize,
    err_ptr: *mut *mut u8,
    err_len: *mut usize,
) -> i32 {
    respond(req_ptr, req_len, out_ptr, out_len, err_ptr, err_len, |input| {
        let model: Model =
            serde_json::from_slice(input).map_err(|e| format!("invalid model JSON: {e}"))?;
        let mesh = crate::generate(&model)?;
        serde_json::to_vec(&mesh).map_err(|e| format!("serialize error: {e}"))
    })
}

/// Build a full coilEM `ArtifactResponse` JSON from a `MeshRequest` JSON payload.
/// Returns 0 on success, non-zero on error.
#[no_mangle]
pub unsafe extern "C" fn magnetomesh_build_artifact_json(
    req_ptr: *const u8,
    req_len: usize,
    out_ptr: *mut *mut u8,
    out_len: *mut usize,
    err_ptr: *mut *mut u8,
    err_len: *mut usize,
) -> i32 {
    respond(req_ptr, req_len, out_ptr, out_len, err_ptr, err_len, |input| {
        let req: MeshRequest =
            serde_json::from_slice(input).map_err(|e| format!("invalid mesh request JSON: {e}"))?;
        let response = build_artifact(req)?.into_response()?;
        serde_json::to_vec(&response).map_err(|e| format!("serialize error: {e}"))
    })
}

/// Free a buffer previously returned by `magnetomesh_*_json`.
#[no_mangle]
pub unsafe extern "C" fn magnetomesh_free_buffer(ptr: *mut u8, len: usize) {
    if ptr.is_null() {
        return;
    }
    let slice_ptr = std::ptr::slice_from_raw_parts_mut(ptr, len);
    drop(Box::from_raw(slice_ptr));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_panic_is_an_error_and_not_the_end_of_the_process() {
        let input = b"{}";
        let (mut out, mut out_len) = (std::ptr::null_mut(), 0usize);
        let (mut err, mut err_len) = (std::ptr::null_mut(), 0usize);
        let code = unsafe {
            respond(
                input.as_ptr(), input.len(), &mut out, &mut out_len, &mut err, &mut err_len,
                |_| panic!("node {} is missing", 7),
            )
        };
        assert_eq!(code, 1);
        assert!(out.is_null());
        let text = unsafe { String::from_utf8_lossy(slice::from_raw_parts(err, err_len)).into_owned() };
        assert_eq!(text, "MagnetoMesh stopped on an internal error: node 7 is missing");
        unsafe { magnetomesh_free_buffer(err, err_len) };
    }
}
