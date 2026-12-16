"""Keep only keyed fingerprints on the public state branch."""
import hashlib
import hmac
import os
import subprocess
import sys
from pathlib import Path

import check_myoffice_news as news


def fingerprint(key):
    return hmac.new(os.environ["STATE_KEY"].encode(), key.encode(), hashlib.sha256).hexdigest()


def publish(path, seen):
    path.write_text("\n".join(sorted(seen)) + "\n", encoding="ascii")
    def git(*args):
        subprocess.run(["git", "-C", str(path.parent), *args], check=True)
    git("add", "seen")
    git("-c", "user.name=github-actions[bot]", "-c",
        "user.email=41898282+github-actions[bot]@users.noreply.github.com",
        "commit", "-m", "Update news fingerprints")
    git("push", "origin", "HEAD:refs/heads/news-state")


def main():
    path = Path("history/seen")
    seen = set(path.read_text(encoding="ascii").splitlines())
    if fingerprint("state-v1") not in seen:
        raise RuntimeError("Invalid history or key")
    client = news.MyOfficeClient(os.environ["MYOFFICE_USERNAME"],
                                 os.environ["MYOFFICE_PASSWORD"], 20)
    print("Login", flush=True)
    client.login()
    print("Read pending", flush=True)
    pending = client.fetch_pending_news(news.DEFAULT_NEWS_URL)
    print("Read archive", flush=True)
    archived = client.fetch_archived_news(news.DEFAULT_ARCHIVED_NEWS_URL, max_pages=0)
    original = seen.copy()
    seen.update(fingerprint(item.key) for item in archived)
    fresh = {fingerprint(item.key): item for item in pending if fingerprint(item.key) not in seen}
    print(f"Pending {len(pending)}, archived {len(archived)}, new {len(fresh)}", flush=True)
    if os.getenv("DRY_RUN") == "true":
        return
    # Checkpoint each accepted Telegram batch before attempting another.
    while fresh:
        batch = {}
        for key, item in fresh.items():
            candidate = news.build_message([*batch.values(), item])
            if batch and len(candidate) > 3900:
                break
            batch[key] = item
        news.notify_telegram(os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_CHAT_ID"],
                             news.build_message(list(batch.values()))[:3900], timeout=20)
        seen.update(batch)
        publish(path, seen)
        for key in batch:
            del fresh[key]
        original = seen.copy()
    if original != seen:
        publish(path, seen)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        sys.exit(f"Check failed: {type(exc).__name__} {getattr(exc, 'code', '')}")
