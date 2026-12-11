"""原稿で引用した文献ごとに, 文献の PDF と本文を確かめた記録がそろっているかを検査する.

使い方 (リポジトリの一番上のディレクトリで実行する):

    uv run tools/check_refs.py

paper.tex と, そこから \\input, \\include で読み込む .tex を対象に, 引用の命令
(\\cite, \\citep, \\nocite など, 名前に cite を含む命令) から文献の名前を集め,
名前ごとに次の 4 つを確かめる. \\nocite{*} があれば references.bib の全件を確かめる.

1. references.bib にその名前の文献がある.
2. literature/<名前>.pdf があり, 空でない (文献の本文を手元に保存した).
3. literature/<名前>.md がある (本文を読んで確かめた記録).
4. その記録の各欄が書かれていて, 記入していない欄 (「(記入」で始まる欄) が残っていない.

すべてそろえば 0, 欠けがあれば 1 で終了する. 標準ライブラリだけを使う.
\\cites{a}{b} のように 1 つの命令で波括弧を複数並べる書き方は, 最初の波括弧だけを読む.

--hook を付けると, codex の hook から呼ぶ形になる. 欠けがあれば結果を標準エラーに書いて
終了コード 2 で終わり, codex はその内容をエージェントへ返す. そろっていれば何も書かずに 0 で終わる.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = ROOT / "paper.tex"
BIB = ROOT / "references.bib"
LIT = ROOT / "literature"
PLACEHOLDER = "(記入"
SECTIONS = [
    "書誌",
    "読んだ箇所",
    "内容の要約",
    "原稿のどこで, 何の根拠として引用するか",
    "確かめた人と日付",
]

CITE = re.compile(r"\\[a-zA-Z]*cite[a-zA-Z]*\*?\s*(?:\[[^\]]*\]\s*)*\{([^}]*)\}")
INPUT = re.compile(r"\\(?:input|include)\s*\{([^}]*)\}")
VERB = re.compile(r"\\verb\*?(\S).*?\1")
COMMENT = re.compile(r"(?<!\\)((?:\\\\)*)%.*")
BIB_ENTRY = re.compile(r"^\s*@(\w+)\s*[{(]\s*([^,\s]+)\s*,", re.MULTILINE)
BAD_NAME = re.compile(r'[<>:"/\\|?*\s]')


class ReadError(Exception):
    pass


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ReadError(
            f"{path.relative_to(ROOT).as_posix()} を UTF-8 として読めません"
            " (VSCode の右下の文字コードを UTF-8 にして保存し直してください)"
        )


def clean(text: str) -> str:
    """\\verb の中身と, % から行末までのコメントを除く (\\% は記号なので残す)."""
    lines = []
    for line in text.splitlines():
        line = VERB.sub("", line)
        lines.append(COMMENT.sub(r"\1", line))
    return "\n".join(lines)


def tex_files() -> list[Path]:
    """paper.tex から \\input, \\include をたどって, ビルドで読む .tex を集める."""
    found: list[Path] = []
    todo = [MAIN]
    while todo:
        path = todo.pop(0)
        if path in found or not path.is_file():
            continue
        found.append(path)
        for name in INPUT.findall(clean(read_text(path))):
            name = name.strip()
            child = ROOT / (name if name.endswith(".tex") else name + ".tex")
            todo.append(child)
    return found


def cited_keys(in_bib: list[str]) -> list[str]:
    keys: list[str] = []
    for tex in tex_files():
        for group in CITE.findall(clean(read_text(tex))):
            for key in group.split(","):
                key = key.strip()
                names = in_bib if key == "*" else [key]
                for name in names:
                    if name and name not in keys:
                        keys.append(name)
    return keys


def bib_keys() -> list[str]:
    if not BIB.exists():
        return []
    return [
        key
        for kind, key in BIB_ENTRY.findall(read_text(BIB))
        if kind.lower() not in ("comment", "string", "preamble")
    ]


def note_problems(key: str, text: str) -> list[str]:
    found: list[str] = []
    parts = re.split(r"^##\s+(.+?)\s*$", text, flags=re.MULTILINE)
    bodies = {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    for name in SECTIONS:
        if name not in bodies:
            found.append(f"literature/{key}.md に欄「{name}」がありません (TEMPLATE.md の見出しを残してください)")
        elif not bodies[name]:
            found.append(f"literature/{key}.md の欄「{name}」が空です")
    if PLACEHOLDER in text:
        found.append(f"literature/{key}.md に記入していない欄 (「(記入」で始まる欄) が残っています")
    return found


def problems_for(key: str, in_bib: list[str]) -> list[str]:
    found: list[str] = []
    if key not in in_bib:
        found.append("references.bib にこの名前の文献がありません")
    if BAD_NAME.search(key):
        found.append(
            "この名前はファイル名に使えない文字 (: / \\ * ? \" < > | や空白) を含みます."
            " 英数字だけの名前 (例 tanaka2020) に変えてください"
        )
        return found
    pdf = LIT / f"{key}.pdf"
    if not pdf.is_file() or pdf.stat().st_size == 0:
        found.append(f"literature/{key}.pdf がありません (本文の PDF を保存してください)")
    note = LIT / f"{key}.md"
    if not note.is_file():
        found.append(f"literature/{key}.md がありません (literature/TEMPLATE.md を写して記録を書いてください)")
    else:
        try:
            found.extend(note_problems(key, read_text(note)))
        except ReadError as error:
            found.append(str(error))
    return found


def report(hook: bool, lines: list[str], failed: bool) -> int:
    if hook:
        if failed:
            print(
                "文献の検査が通りません. 次の欠けを補ってください."
                " 本文で確かめられない文献は, その文献を根拠にした主張ごと見直してください.",
                file=sys.stderr,
            )
            print("\n".join(lines), file=sys.stderr)
            return 2
        return 0
    print("\n".join(lines))
    return 1 if failed else 0


def main() -> int:
    hook = "--hook" in sys.argv[1:]
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except AttributeError:
            pass
    if not MAIN.is_file():
        return report(hook, ["paper.tex がありません (リポジトリの一番上のディレクトリで実行してください)"], True)
    try:
        in_bib = bib_keys()
        keys = cited_keys(in_bib)
    except ReadError as error:
        return report(hook, [str(error)], True)
    if not keys:
        return report(hook, [] if hook else ["原稿に引用がありません."], False)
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
    return report(hook, lines, failed > 0)


if __name__ == "__main__":
    sys.exit(main())
