"""Higgsfield API + Seedance 2.5 example (official SDK, subscribe). Billable: one 5 s 720p generation.
Run on the server:  /data/venv/bin/python hf_example.py"""
import sys
import hf
import higgsfield_client

MODEL = 'bytedance/seedance-2.5/text-to-video'


def main():
    if not hf.load_key():
        print('BLOCKED: no Higgsfield API key on the server (set HF_KEY, /data/.env.local, or Settings > Higgsfield API key)')
        return 2
    last = {}

    def on_update(status):
        last['status'] = status
        print('status:', type(status).__name__, flush=True)

    try:
        result = higgsfield_client.subscribe(
            MODEL,
            arguments={'prompt': 'A cinematic scene at sunset', 'duration': 5, 'resolution': '720p', 'aspect_ratio': '16:9'},
            on_enqueue=lambda rid: print('request_id:', rid, flush=True),
            on_queue_update=on_update,
        )
    except higgsfield_client.CredentialsMissedError:
        print('BLOCKED: Higgsfield credentials missing or malformed (expected key-id:key-secret)')
        return 2
    except higgsfield_client.InsufficientCreditsError:
        print('FAILED: the Higgsfield API balance is too low for this request')
        return 1
    except higgsfield_client.HiggsfieldClientError as e:
        print('FAILED: Higgsfield API error:', type(e).__name__, str(e)[:300])
        return 1

    st = last.get('status')
    state = (result or {}).get('status') if isinstance(result, dict) else None
    if isinstance(st, (higgsfield_client.Failed, higgsfield_client.NSFW, higgsfield_client.Cancelled)) or state in ('failed', 'nsfw', 'canceled'):
        kind = state or type(st).__name__
        print(f'FAILED: request ended as {kind}', (result or {}).get('error', '') if isinstance(result, dict) else '')
        return 1
    url = ((result or {}).get('video') or {}).get('url') if isinstance(result, dict) else None
    if not url:
        print('FAILED: completed without a video URL; response keys:', list(result.keys()) if isinstance(result, dict) else type(result))
        return 1
    print('VIDEO_URL:', url)
    return 0


if __name__ == '__main__':
    sys.exit(main())
