"""Gnani Timbre TTS preflight: show the exact request Raksha would send, without sending it.

Dry run (default, no network, no credits):
    python -m plugins.raksha.tts_preflight
    python -m plugins.raksha.tts_preflight --lang kn-IN --text "..."

One controlled live request (consumes credits; needs explicit opt-in on BOTH flags):
    RAKSHA_LIVE_SPEECH=1 python -m plugins.raksha.tts_preflight --send --out /path/to/out.wav

The API key value is never printed; only its source (the environment variable name) is shown.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import scripts, speech

DEFAULT_TEXT = scripts.SIM_NOTICE["en"]


def build_preview(text: str, lang: str) -> dict:
    status = speech.tts_status()
    client = speech.TimbreTTS(cache=None)
    body = speech.build_tts_request_body(
        text=text, voice=client.voice, model=client.model, language=lang,
        speed=client.speed, sample_rate=client.sample_rate,
    )
    auth_header = "Authorization: Bearer <redacted>" if client.auth_type == "bearer" else "X-API-Key-ID: <redacted>"
    return {
        "would_send": {
            "method": "POST",
            "url": client.endpoint,
            "headers": ["Content-Type: application/json", auth_header, "X-API-Request-ID: req_<random>"],
            "json": body,
        },
        "config": {
            "key_source": status["key_source"],
            "live_enabled": status["live_enabled"],
            "active_provider": status["active_provider"],
            "fallback_reason": status["fallback_reason"],
            "voice_in_local_catalog": status["voice_in_local_catalog"],
            "text_chars": len(text),
        },
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--text", default=DEFAULT_TEXT)
    ap.add_argument("--lang", default="en-IN", choices=["en-IN", "hi-IN", "kn-IN"])
    ap.add_argument("--send", action="store_true", help="Make ONE live Timbre request (consumes credits).")
    ap.add_argument("--out", default=None, help="Where to write the WAV when --send is used.")
    args = ap.parse_args(argv)

    preview = build_preview(args.text, args.lang)
    print(json.dumps(preview, indent=2, ensure_ascii=False))

    if not args.send:
        print("\nDRY RUN: no request sent, no credits used. Re-run with --send (and RAKSHA_LIVE_SPEECH=1) to test live.")
        return 0
    if not speech.live_speech_enabled():
        print("\nREFUSED: --send requires RAKSHA_LIVE_SPEECH=1 in the environment. No request sent.", file=sys.stderr)
        return 2
    if not preview["config"]["key_source"]:
        print("\nREFUSED: no Gnani API key configured. No request sent.", file=sys.stderr)
        return 2
    if not args.out:
        print("\nREFUSED: --out is required with --send.", file=sys.stderr)
        return 2

    t0 = time.perf_counter()
    try:
        res = speech.TimbreTTS(cache=None).synthesize_with_metadata(text=args.text, lang=args.lang, use_cache=False)
    except Exception as exc:  # error messages from speech.py never include the key
        print(f"\nLIVE TEST FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    with open(args.out, "wb") as fh:
        fh.write(res["audio_bytes"])
    print(f"\nLIVE TEST OK: {len(res['audio_bytes'])} bytes WAV in {time.perf_counter() - t0:.2f}s -> {args.out}"
          f" (model {res['model']}, voice {res['voice']}, lang {res['language']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
