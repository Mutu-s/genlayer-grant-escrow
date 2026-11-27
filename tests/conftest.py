"""Workarounds for genlayer-test 0.30.2 direct mode with GenVM v0.4 runners.

1. LLM mock: gltest json-parses the mocked response and hands the SDK a dict,
   but the v0.4 SDK's exec_prompt(response_format="json") expects JSON *text*.
2. Value transfers: gltest has no handler for EmitExternalMessage
   (gl.chain.Account(...).emit_transfer). Record them on the VM instead.
"""
import json

import gltest.direct.wasi_mock as wasi_mock

_llm = wasi_mock._handle_llm_request
_gl_call = wasi_mock._handle_gl_call


def _llm_as_text(vm, data):
    res = _llm(vm, data)
    if isinstance(res, dict) and isinstance(res.get("ok"), (dict, list)):
        return {"ok": json.dumps(res["ok"])}
    return res


def _gl_call_with_transfers(vm, request):
    if isinstance(request, dict) and "EmitExternalMessage" in request:
        msg = request["EmitExternalMessage"]
        if not hasattr(vm, "transfers"):
            vm.transfers = []
        addr = msg["address"]
        raw = addr.as_bytes if hasattr(addr, "as_bytes") else bytes(addr)
        vm.transfers.append(("0x" + raw.hex(), int(msg["value"])))
        return {"ok": None}
    return _gl_call(vm, request)


wasi_mock._handle_llm_request = _llm_as_text
wasi_mock._handle_gl_call = _gl_call_with_transfers
