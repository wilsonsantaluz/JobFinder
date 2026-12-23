"""Sonda slugs conhecidos nos ATS públicos e grava os que existem em ats_seeds.json.
Uso: python tools/probe_seeds.py slugs.txt saida.json   (uma empresa por linha: slug[|Nome])"""
import json, sys
sys.path.insert(0, ".")
from jobfinder import Client
import ats

def main(src, out):
    client = Client(interval=0.6)
    boards, seen = [], set()
    for line in open(src, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        slug, _, name = line.partition("|")
        name = name or slug.title()
        for kind in ats.PROBE_ORDER:
            if kind in ("recruitee", "gupy") and not ats.LABEL.match(slug):
                continue
            try:
                raw = ats.ADAPTERS[kind](client, slug)
            except Exception:
                continue
            tech = len(ats.tech_jobs(raw))
            if raw:
                boards.append({"ats": kind, "board": slug, "company": name, "listed": len(raw), "tech": tech})
                print(f"{kind:16}{slug:24}{len(raw):5} vagas, {tech:4} tech", flush=True)
    boards = [b for b in boards if (b["ats"], b["board"]) not in seen and not seen.add((b["ats"], b["board"]))]
    json.dump({"boards": [{k: b[k] for k in ("ats", "board", "company")} for b in boards]}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("boards:", len(boards))

main(sys.argv[1], sys.argv[2])
