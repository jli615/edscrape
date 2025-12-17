import os
import re
import sys
import time
import argparse
import json
from typing import Any, Dict, List, Optional, Tuple

import requests
import pandas as pd


DEFAULT_BASE_URL = "https://us.edstem.org"


def normalize_prefix(s: str) -> str:
    # Lowercase + collapse whitespace for robust "startswith"
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def title_starts_with_special(title: str, prefix: str) -> bool:
    """
    True if title starts with prefix, allowing minor punctuation/spacing variations.
    Examples accepted:
      "Special Participation A: Week 3"
      "Special Participation A - Reflection"
      "Special Participation A   (something)"
    """
    t = (title or "").strip()
    p = (prefix or "").strip()

    if not t or not p:
        return False

    # Case-insensitive, ignore repeated spaces
    t_norm = normalize_prefix(t)
    p_norm = normalize_prefix(p)

    if not t_norm.startswith(p_norm):
        return False

    return True


def strip_special_prefix(title: str, prefix: str) -> str:
    """
    Remove prefix from start of title plus optional separators like ':', '-', '—', '|'.
    """
    t = (title or "").strip()
    if not title_starts_with_special(t, prefix):
        return t

    # Remove prefix with original casing by slicing using regex
    # Build a permissive regex:
    # ^\s*Special Participation A\s*[:\-—|]?\s*(.*)$
    p_esc = re.escape(prefix.strip())
    pat = re.compile(rf"^\s*{p_esc}\s*[:\-—|]?\s*(.*)\s*$", re.IGNORECASE)
    m = pat.match(t)
    if not m:
        # fallback: crude slice
        return t[len(prefix):].lstrip(" :\\-—|")
    cleaned = m.group(1).strip()
    return cleaned


def html_to_text(s: str) -> str:
    """
    Ed sometimes returns HTML-ish strings. Keep it simple: strip tags crudely.
    This won't be perfect, but good enough for CSV context.
    """
    if not s:
        return ""
    # Replace <br> and </p> with newlines
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</p\s*>", "\n", s)
    # Strip remaining tags
    s = re.sub(r"<[^>]+>", "", s)
    # Unescape a few common entities
    s = s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    # Collapse extra whitespace
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s


class EdClient:
    """
    Minimal Ed API client using your personal API token.
    We keep it defensive because Ed may vary some fields.
    """
    def __init__(self, token: str, base_url: str = DEFAULT_BASE_URL, sleep: float = 0.2, debug: bool = False):
        self.base_url = base_url.rstrip("/")
        self.sleep = sleep
        self.debug = debug
        self.sess = requests.Session()
        self.sess.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "ed-export-script/1.0",
        })

    def _get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
        url = f"{self.base_url}{path}"
        if self.debug:
            print(f"DEBUG: Requesting {url} with params {params}", file=sys.stderr)
        r = self.sess.get(url, params=params, timeout=30)
        
        if self.debug:
            print(f"DEBUG: Response status: {r.status_code}, Content-Type: {r.headers.get('Content-Type')}", file=sys.stderr)
            print(f"DEBUG: Response length: {len(r.text)} bytes", file=sys.stderr)
        
        if r.status_code >= 400:
            error_msg = f"GET {url} failed: {r.status_code}"
            if r.text:
                error_msg += f"\nResponse: {r.text[:500]}"
            raise RuntimeError(error_msg)
        
        # Check if response is empty
        if not r.text.strip():
            raise RuntimeError(f"GET {url} returned empty response (status {r.status_code}). Check if the API endpoint is correct.")
        
        # Check content type and handle non-JSON responses
        content_type = r.headers.get('Content-Type', '').lower()
        if 'application/json' not in content_type and r.text.strip():
            raise RuntimeError(f"GET {url} returned non-JSON response (Content-Type: {content_type}). Response preview: {r.text[:500]}")
        
        try:
            return r.json()
        except ValueError as e:
            # Show what we actually got
            raise RuntimeError(f"GET {url} failed to parse JSON: {e}\nResponse preview (first 500 chars): {r.text[:500]}\nFull response length: {len(r.text)} bytes")

    def list_threads(self, course_id: int, limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        # Common endpoint shape used by Ed: /api/courses/{course_id}/threads
        return self._get(f"/api/courses/{course_id}/threads", params={"limit": limit, "offset": offset})

    def get_thread(self, course_id: int, thread_id: int) -> Dict[str, Any]:
        # Thread detail endpoint often: /api/courses/{course_id}/threads/{thread_id}
        return self._get(f"/api/courses/{course_id}/threads/{thread_id}")

    def thread_url(self, course_id: int, thread_id: int) -> str:
        return f"{self.base_url}/courses/{course_id}/discussion/{thread_id}"


def extract_author_name(thread_obj: Dict[str, Any]) -> str:
    # Try multiple common places for author/user info
    for key in ("user", "author", "creator"):
        v = thread_obj.get(key)
        if isinstance(v, dict):
            return (v.get("name") or v.get("full_name") or v.get("email") or "").strip()
        if isinstance(v, str):
            return v.strip()

    # Some responses have nested "question.user"
    q = thread_obj.get("question")
    if isinstance(q, dict):
        u = q.get("user")
        if isinstance(u, dict):
            return (u.get("name") or u.get("full_name") or u.get("email") or "").strip()

    return ""


def extract_text_context(thread_detail: Dict[str, Any]) -> str:
    """
    Best-effort: grab "question" content and/or first post content.
    Different Ed responses store these differently.
    """
    chunks: List[str] = []

    # Common: thread_detail["question"]["content"] or ["document"]
    q = thread_detail.get("question")
    if isinstance(q, dict):
        for k in ("content", "document", "text", "body", "html"):
            if isinstance(q.get(k), str) and q.get(k).strip():
                chunks.append(q.get(k).strip())
                break

    # Sometimes top-level content exists
    for k in ("content", "document", "text", "body", "html"):
        if isinstance(thread_detail.get(k), str) and thread_detail.get(k).strip():
            chunks.append(thread_detail.get(k).strip())
            break

    # Common: posts list (first post is the question)
    posts = thread_detail.get("posts") or thread_detail.get("answers") or thread_detail.get("comments")
    if isinstance(posts, list) and posts:
        # try to find first post-like thing with a content field
        for post in posts[:3]:
            if not isinstance(post, dict):
                continue
            for k in ("content", "document", "text", "body", "html"):
                if isinstance(post.get(k), str) and post.get(k).strip():
                    chunks.append(post.get(k).strip())
                    break
            if chunks:
                break

    # Deduplicate while preserving order
    seen = set()
    cleaned: List[str] = []
    for c in chunks:
        c2 = c.strip()
        if c2 and c2 not in seen:
            seen.add(c2)
            cleaned.append(c2)

    # Convert to plain-ish text
    joined = "\n\n---\n\n".join(cleaned)
    return html_to_text(joined)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--course-id", type=int, required=True, help="Number in your Ed course URL: /courses/<course_id>/...")
    ap.add_argument("--prefix", type=str, default="Special Participation A")
    ap.add_argument("--out", type=str, default="special_participation_a.csv")
    ap.add_argument("--base-url", type=str, default=DEFAULT_BASE_URL)
    ap.add_argument("--limit", type=int, default=50, help="Threads per page")
    ap.add_argument("--sleep", type=float, default=0.2, help="Polite delay between requests")
    ap.add_argument("--max", type=int, default=10_000, help="Safety cap on total threads scanned")
    ap.add_argument("--debug", action="store_true", help="Print debug information about API responses")
    args = ap.parse_args()

    token = os.getenv("ED_API_TOKEN")
    if not token:
        print("ERROR: ED_API_TOKEN env var not set.", file=sys.stderr)
        sys.exit(1)

    ed = EdClient(token=token, base_url=args.base_url, sleep=args.sleep, debug=args.debug)

    matches: List[Dict[str, Any]] = []
    offset = 0
    scanned = 0
    should_stop = False

    print(f"Starting scan for threads with prefix '{args.prefix}'...", file=sys.stderr)

    while True:
        try:
            resp = ed.list_threads(args.course_id, limit=args.limit, offset=offset)
        except Exception as e:
            print(f"ERROR: Failed to list threads at offset {offset}: {e}", file=sys.stderr)
            break

        if args.debug:
            print(f"DEBUG: Response type: {type(resp)}", file=sys.stderr)
            if isinstance(resp, dict):
                print(f"DEBUG: Response keys: {list(resp.keys())}", file=sys.stderr)
                if offset == 0:  # Only dump first response to avoid spam
                    print(f"DEBUG: First response sample: {json.dumps(resp, indent=2)[:500]}...", file=sys.stderr)
            elif isinstance(resp, list):
                print(f"DEBUG: Response is a list with {len(resp)} items", file=sys.stderr)
                if offset == 0 and resp:
                    print(f"DEBUG: First item keys: {list(resp[0].keys()) if isinstance(resp[0], dict) else 'not a dict'}", file=sys.stderr)

        # Threads might be under different keys
        threads = None
        for key in ("threads", "results", "data", "items"):
            if isinstance(resp, dict) and isinstance(resp.get(key), list):
                threads = resp[key]
                if args.debug:
                    print(f"DEBUG: Found threads under key '{key}'", file=sys.stderr)
                break
        if threads is None and isinstance(resp, list):
            threads = resp
            if args.debug:
                print(f"DEBUG: Response is a direct list", file=sys.stderr)

        if not threads:
            if args.debug:
                print(f"DEBUG: No threads found. Response structure: {type(resp)}", file=sys.stderr)
                if isinstance(resp, dict):
                    print(f"DEBUG: Available keys: {list(resp.keys())}", file=sys.stderr)
            print(f"No more threads found at offset {offset}. Stopping.", file=sys.stderr)
            break

        print(f"Processing batch: {len(threads)} threads (offset {offset}, scanned {scanned} total)", file=sys.stderr)

        for t in threads:
            if not isinstance(t, dict):
                continue
            scanned += 1
            if scanned > args.max:
                print(f"Stopped after scanning {args.max} threads (safety cap).", file=sys.stderr)
                should_stop = True
                break

            title = (t.get("title") or t.get("subject") or "").strip()
            if args.debug and scanned <= 5:
                print(f"DEBUG: Thread {scanned} title: '{title}'", file=sys.stderr)
            if not title_starts_with_special(title, args.prefix):
                continue

            thread_id = t.get("id") or t.get("thread_id") or t.get("discussion_id")
            if thread_id is None:
                continue
            try:
                thread_id_int = int(thread_id)
            except Exception:
                continue

            # Pull full thread detail to get body text reliably
            try:
                detail = ed.get_thread(args.course_id, thread_id_int)
            except Exception as e:
                print(f"WARNING: Failed to get thread {thread_id_int}: {e}", file=sys.stderr)
                # Fall back to using summary data from list
                detail = t

            author = extract_author_name(detail) or extract_author_name(t)
            text = extract_text_context(detail)

            matches.append({
                "title_clean": strip_special_prefix(title, args.prefix),
                "name": author,
                "text": text,
                "url": ed.thread_url(args.course_id, thread_id_int),
                "thread_id": thread_id_int,
                "title_raw": title,
            })
            print(f"  Matched: {title[:60]}... (by {author})", file=sys.stderr)

        if should_stop:
            break

        offset += len(threads)

        # Some APIs supply has_more or pagination info
        if isinstance(resp, dict):
            if resp.get("has_more") is False:
                break
            # Also check for empty results indicating end
            if len(threads) == 0:
                break

    df = pd.DataFrame(matches)

    # Keep your requested columns first
    cols = ["title_clean", "name", "text", "url"]
    # Keep helpful extras at end (optional)
    for c in ["thread_id", "title_raw"]:
        if c in df.columns:
            cols.append(c)
    df = df[cols] if not df.empty else pd.DataFrame(columns=cols)

    df.to_csv(args.out, index=False)
    print(f"\nSummary:", file=sys.stderr)
    print(f"  Scanned: {scanned} total threads", file=sys.stderr)
    print(f"  Matched: {len(matches)} threads with prefix '{args.prefix}'", file=sys.stderr)
    print(f"  Output: {args.out}", file=sys.stderr)
    
    if len(matches) == 0 and scanned > 0:
        print(f"\nWARNING: No matches found despite scanning {scanned} threads.", file=sys.stderr)
        print(f"  Consider running with --debug to see what titles were found.", file=sys.stderr)


if __name__ == "__main__":
    main()
