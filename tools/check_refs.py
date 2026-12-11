"""原稿で引用した文献ごとに, 文献の PDF と本文を確かめた記録がそろっているかを検査する.

使い方 (リポジトリの一番上のディレクトリで実行する):

    uv run tools/check_refs.py

一番上のディレクトリにある .tex の \\cite{...} (\\citep, \\nocite なども含む) から文献の名前を集め,
名前ごとに次の 4 つを確かめる.

1. references.bib にその名前の文献がある.
2. literature/<名前>.pdf がある (文献の本文を手元に保存した).
3. literature/<名前>.md がある (本文を読んで確かめた記録).
4. その記録に, 記入していない欄 (「(記入」で始まる欄) が残っていない.

すべてそろえば 0, 欠けがあれば 1 で終了する. 標準ライブラリだけを使う.

--hook を付けると, codex の hook から呼ぶ形になる. 欠けがあれば結果を標準エラーに書いて
終了コード 2 で終わり, codex はその内容をエージェントへ返す. そろっていれば何も書かずに 0 で終わる.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIB = ROOT / "references.bib"
LIT = ROOT / "literature"
PLACEHOLDER = "(記入"

CITE = re.compile(r"\\(?:no)?cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{([^}]*)\}")
BIB_ENTRY = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,")


def strip_comments(text: str) -> str:
    """% から行末までのコメントを除く (\\% は記号なので残す)."""
    return "\n".join(re.sub(r"(?<!\\)%.*", "", line) for line in text.splitlines())


def cited_keys() -> list[str]:
    keys: list[str] = []
    for tex in sorted(ROOT.glob("*.tex")):
        body = strip_comments(tex.read_text(encoding="utf-8"))
        for group in CITE.findall(body):
            for key in group.split(","):
                key = key.strip()
                if key and key != "*" and key not in keys:
                    keys.append(key)
    return keys


def bib_keys() -> set[str]:
    if not BIB.exists():
        return set()
    text = BIB.read_text(encoding="utf-8")
    return {
        key
        for kind, key in BIB_ENTRY.findall(text)
        if kind.lower() not in ("comment", "string", "preamble")
    }


def problems_for(key: str, in_bib: set[str]) -> list[str]:
    found: list[str] = []
    if key not in in_bib:
        found.append("references.bib にこの名前の文献がありません")
    if not (LIT / f"{key}.pdf").exists():
        found.append(f"literature/{key}.pdf がありません (本文の PDF を保存してください)")
    note = LIT / f"{key}.md"
    if not note.exists():
        found.append(f"literature/{key}.md がありません (literature/TEMPLATE.md を写して記録を書いてください)")
    elif PLACEHOLDER in note.read_text(encoding="utf-8"):
        found.append(f"literature/{key}.md に記入していない欄 (「(記入」で始まる欄) が残っています")
    return found


def main() -> int:
    hook = "--hook" in sys.argv[1:]
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    keys = cited_keys()
    if not keys:
        if not hook:
            print("原稿に \\cite がありません.")
        return 0
    in_bib = bib_keys()
    lines: list[str] = []
    failed = 0
    for key in keys:
        found = problems_for(key, in_bib)
        if found:
            failed += 1
            lines.append(f"NG {key}")
            lines.extend(f"   - {item}" for item in found)
        elif not hook:
            lines.append(f"OK {key}")
    lines.append("")
    lines.append(f"引用した文献 {len(keys)} 件のうち, そろっていないもの {failed} 件")
    if hook:
        if failed:
            print("文献の検査が通りません. 次の欠けを補うか, その引用を外してください.", file=sys.stderr)
            print("\n".join(lines), file=sys.stderr)
            return 2
        return 0
    print("\n".join(lines))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
