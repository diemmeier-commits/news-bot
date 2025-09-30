#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse, sys, re, hashlib
from datetime import datetime, timezone
import pandas as pd
import feedparser
from dateutil import parser as dtparse
from bs4 import BeautifulSoup

DEFAULT_FEEDS = [
    # International
    "https://www.reuters.com/rssFeed/worldNews",
    "https://feeds.bbci.co.uk/news/world/rss.xml",
    "https://www.apnews.com/apf-topnews?format=atom",
    "https://www.ft.com/?format=rss",
    # DACH / CH
    "https://www.srf.ch/news/bnf/rss/164",
    "https://www.nzz.ch/recent.rss",
    "https://www.tagesanzeiger.ch/service/rss.html",
    "https://www.handelsblatt.com/contentexport/feed/schlagzeilen",
    "https://www.faz.net/rss/aktuell/",
    # Wirtschaft/Finanzen
    "https://www.wsj.com/xml/rss/3_7014.xml",
]

def clean_html(text: str) -> str:
    if not text:
        return ""
    return BeautifulSoup(text, "html.parser").get_text(" ", strip=True)

def parse_date(entry):
    for key in ("published", "updated", "created"):
        val = entry.get(key)
        if val:
            try:
                return dtparse.parse(val)
            except Exception:
                pass
    for key in ("published_parsed","updated_parsed","created_parsed"):
        t = entry.get(key)
        if t:
            try:
                return datetime(*t[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    return None

def dedupe(rows, keys=("title","link")):
    seen = set()
    out = []
    for r in rows:
        sig = "||".join(str(r.get(k,"")) for k in keys)
        h = hashlib.sha1(sig.encode("utf-8")).hexdigest()
        if h not in seen:
            seen.add(h)
            out.append(r)
    return out

def fetch_feed(url, timeout=20):
    try:
        fp = feedparser.parse(url, request_headers={"User-Agent":"news-bot/1.0"},
                              response_headers={"Accept":"application/rss+xml, application/atom+xml"})
        return fp.entries, None
    except Exception as e:
        return [], f"{url}: {e}"

def match_keywords(text, keywords, mode):
    if not keywords:
        return True
    txt = text.lower()
    if mode == "any":
        return any(k in txt for k in keywords)
    elif mode == "all":
        return all(k in txt for k in keywords)
    else:
        return bool(re.search(mode, txt))

def main():
    p = argparse.ArgumentParser(description="Fetch latest news from multiple RSS/Atom feeds.")
    p.add_argument("--feeds", nargs="*", help="Feed URLs (override defaults).")
    p.add_argument("--max", type=int, default=150, help="Max items to show after dedupe.")
    p.add_argument("--contains", nargs="*", help="Filter by keywords (case-insensitive).")
    p.add_argument("--mode", choices=["any","all","regex"], default="any", help="Keyword match mode.")
    p.add_argument("--hours", type=int, default=72, help="Only include items within last N hours (0 = ignore).")
    p.add_argument("--save-csv", help="Path to save CSV.")
    p.add_argument("--save-md", help="Path to save Markdown.")
    p.add_argument("--show-source", action="store_true", help="Print source/feed in output.")
    args = p.parse_args()

    feeds = args.feeds if args.feeds else DEFAULT_FEEDS
    rows, errors = [], []

    for url in feeds:
        entries, err = fetch_feed(url)
        if err:
            errors.append(err)
            continue
        for e in entries:
            dt = parse_date(e)
            title = clean_html(e.get("title","")).strip()
            summary = clean_html(e.get("summary","")).strip()
            link = e.get("link","").strip()
            source = clean_html(e.get("source",{}).get("title","")) or e.get("feedburner_origlink","") or ""
            feed_title = (e.get("feed",{}) or {}).get("title","") or source

            rows.append({
                "time": dt,
                "title": title,
                "summary": summary,
                "link": link,
                "source": feed_title or "",
            })

    rows = [r for r in rows if r["title"] or r["summary"]]
    rows = dedupe(rows, keys=("title","link"))
    now = datetime.now(timezone.utc)

    if args.hours and args.hours > 0:
        cutoff = now - pd.Timedelta(hours=args.hours)
        rows = [r for r in rows if (r["time"] or now) >= cutoff]

    if args.contains:
        kws = [k.lower() for k in args.contains]
        filtered = []
        pattern = "|".join(args.contains)
        for r in rows:
            blob = f'{r["title"]} {r["summary"]} {r["source"]}'
            if args.mode == "regex":
                ok = match_keywords(blob, kws, pattern)
            else:
                ok = match_keywords(blob, kws, args.mode)
            if ok:
                filtered.append(r)
        rows = filtered

    rows.sort(key=lambda r: r["time"] or datetime(1970,1,1, tzinfo=timezone.utc), reverse=True)
    rows = rows[: args.max]

    df = pd.DataFrame([{
        "Zeit": r["time"].astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if r["time"] else "",
        "Quelle": r["source"],
        "Titel": r["title"],
        "Kurztext": r["summary"],
        "Link": r["link"],
    } for r in rows])

    pd.set_option("display.max_colwidth", 120)
    out_cols = ["Zeit","Titel","Quelle","Link"] if not args.show_source else ["Zeit","Quelle","Titel","Link"]
    if df.empty:
        print("Keine Treffer.")
    else:
        print(df[out_cols].to_string(index=False))

    if args.save_csv:
        df.to_csv(args.save_csv, index=False)
        print(f"\nGespeichert als CSV: {args.save_csv}")
    if args.save_md:
        with open(args.save_md, "w", encoding="utf-8") as f:
            f.write("| Zeit | Quelle | Titel | Link |\n|---|---|---|---|\n")
            for _, r in df.iterrows():
                f.write(f'| {r["Zeit"]} | {r["Quelle"]} | {r["Titel"].replace("|"," ")} | {r["Link"]} |\n')
        print(f"Gespeichert als Markdown: {args.save_md}")

    if errors:
        print("\nHinweise/Fehler bei einigen Feeds:")
        for e in errors:
            print(" -", e)

if __name__ == "__main__":
    sys.exit(main())
