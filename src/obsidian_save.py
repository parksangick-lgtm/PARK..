"""옵시디언(Obsidian) 볼트에 마크다운 노트를 저장한다.

옵시디언 볼트는 특별한 데이터베이스가 아니라 그냥 `.md` 파일이 들어 있는 폴더다.
그래서 저장은 "정해진 폴더에 마크다운 파일을 쓰는 것"이 전부다.

이 파일은 일부러 표준 라이브러리만 쓴다. pip 설치 없이 단독 실행할 수 있어야
요약 기능과 상관없이 어디서든 노트를 저장할 수 있기 때문이다.

볼트 경로는 옵시디언 설정 파일(obsidian.json)에서 자동으로 찾는다. 그래서 보통은
사용자가 경로를 직접 찾아 입력하지 않아도 된다.

사용 예:
    python src/obsidian_save.py --list-vaults          # 볼트 찾기
    python src/obsidian_save.py --title "제목" --folder "유튜브 요약" \
        --tags 유튜브,요약 --source "https://youtu.be/..." --file 본문.md

본문은 --file 로 넘기는 것을 권한다. 윈도우 PowerShell 은 파이프(|)를 통과하는 글자를
ASCII 로 바꿔서 한글이 ?? 로 조용히 깨진다.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# 옵시디언과 윈도우에서 파일 이름에 쓸 수 없는 글자.
# #, ^, [, ] 는 파일 이름에는 들어가지만 [[내부링크]]를 깨뜨려서 같이 지운다.
FORBIDDEN_FILENAME_CHARS = r'[\\/:*?"<>|#^\[\]]'

# 파일 이름 최대 길이(바이트). 대부분의 파일 시스템 한계가 255바이트라서
# 날짜 접두사와 ".md" 를 붙일 여유를 두고 잡았다.
MAX_FILENAME_BYTES = 150

# 볼트 경로를 기억해 두는 파일. 이게 있으면 어느 폴더에서 실행하든 볼트를 찾는다.
# (.env 는 프로젝트마다 따로 있어서, 홈페이지 작업 폴더 같은 다른 곳에서는 못 읽는다.)
VAULT_CONFIG = Path.home() / ".claude" / "obsidian_vault.txt"


def obsidian_config_candidates() -> list[Path]:
    """옵시디언이 볼트 목록을 적어 두는 파일 위치 후보(윈도우/맥/리눅스)."""
    home = Path.home()
    appdata = os.environ.get("APPDATA", "")
    candidates = [
        Path(appdata) / "obsidian" / "obsidian.json" if appdata else None,
        home / "AppData" / "Roaming" / "obsidian" / "obsidian.json",
        home / "Library" / "Application Support" / "obsidian" / "obsidian.json",
        home / ".config" / "obsidian" / "obsidian.json",
    ]
    return [c for c in candidates if c is not None]


def detect_vaults() -> list[Path]:
    """옵시디언 설정에서 볼트 목록을 읽는다. 최근에 연 것이 앞으로 온다.

    옵시디언은 열어 본 볼트 목록을 obsidian.json 에 적어 둔다. 그래서 사용자가
    경로를 직접 찾아 입력하지 않아도 볼트를 알아낼 수 있다.
    설정 파일 모양이 다르거나 없으면 빈 목록을 돌려주고 조용히 넘어간다.
    """
    for config in obsidian_config_candidates():
        try:
            if not config.is_file():
                continue
            data = json.loads(config.read_text(encoding="utf-8-sig"))
            vaults = data.get("vaults")
            if not isinstance(vaults, dict):
                continue
        except (OSError, ValueError):
            continue

        found = []
        for info in vaults.values():
            if not isinstance(info, dict) or not info.get("path"):
                continue
            path = Path(str(info["path"])).expanduser()
            if path.is_dir():
                # 지금 열려 있는 볼트를 맨 앞으로, 그다음은 최근에 연 순서로.
                found.append((0 if info.get("open") else 1, -int(info.get("ts") or 0), path))

        if found:
            return [path for _, _, path in sorted(found)]
    return []


def load_env_file(path: Path = Path(".env")) -> None:
    """.env 파일이 있으면 KEY=VALUE 를 환경변수로 읽어들인다.

    메모장 등 윈도우 프로그램이 만든 파일은 앞에 보이지 않는 표식(BOM)이 붙는다.
    utf-8-sig 로 읽으면 그 표식을 알아서 떼어낸다. 이 파일의 다른 읽기도 같다.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def save_vault_config(path: str) -> Path:
    """볼트 경로를 홈 폴더에 기억해 둔다(어느 폴더에서 실행해도 찾을 수 있게)."""
    if path == "auto":
        detected = detect_vaults()
        if not detected:
            raise RuntimeError(
                "옵시디언 설정에서 볼트를 찾지 못했습니다. 경로를 직접 알려주세요."
            )
        path = str(detected[0])
    # 윈도우에서 "경로 복사"로 붙여넣으면 따옴표가 같이 들어온다.
    vault = Path(path.strip().strip("'\"")).expanduser()
    if not vault.is_dir():
        raise RuntimeError(f"볼트 폴더가 없습니다: {vault}")
    VAULT_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    VAULT_CONFIG.write_text(str(vault.resolve()), encoding="utf-8")
    return VAULT_CONFIG


def resolve_vault(explicit: str | None = None) -> Path:
    """볼트 폴더를 찾는다.

    --vault > OBSIDIAN_VAULT > 기억해 둔 설정 파일 > 옵시디언 설정에서 자동 찾기.
    마지막 단계 덕분에 보통은 사용자가 경로를 직접 찾을 필요가 없다.
    """
    raw = (explicit or os.environ.get("OBSIDIAN_VAULT", "")).strip().strip("'\"")
    if not raw and VAULT_CONFIG.is_file():
        raw = VAULT_CONFIG.read_text(encoding="utf-8-sig").strip().strip("'\"")
    if not raw:
        detected = detect_vaults()
        if detected:
            return detected[0]
        raise RuntimeError(
            "옵시디언 볼트를 찾지 못했습니다.\n"
            "  옵시디언을 한 번도 실행하지 않았거나, 설치 위치가 다를 수 있습니다.\n"
            "  --list-vaults 로 찾은 볼트를 확인하거나, 아래처럼 직접 알려주세요.\n"
            "     python obsidian_save.py --set-vault \"볼트폴더경로\"\n"
            "  (볼트 폴더 = 옵시디언에서 열어 둔 그 폴더. 안에 .obsidian 폴더가 있습니다.)"
        )

    vault = Path(raw).expanduser()
    if not vault.is_dir():
        raise RuntimeError(f"볼트 폴더가 없습니다: {vault}")
    return vault.resolve()


def vault_has_folder(vault: Path, folder: str) -> bool:
    """이 볼트 안에 그 폴더가 이미 있는지 본다.

    볼트 폴더 이름 자체가 대상 폴더와 같으면(예: `바이브코딩-위키` 를 볼트로 열어 둔 경우)
    target_path 가 한 단계를 건너뛰므로 여기서도 똑같이 건너뛴다. 두 곳의 판정이
    어긋나면 "폴더가 없다"고 잘못 알리게 된다.
    """
    parts = [p for p in Path(folder.replace("\\", "/")).parts if p not in ("..", "/", ".")]
    if not parts:
        return True  # 폴더를 지정하지 않았으면 볼트 바로 밑 — 따질 것이 없다
    if sanitize_filename(parts[0]).casefold() == vault.name.casefold():
        parts = parts[1:]
        if not parts:
            return True
    directory = vault
    for part in parts:
        directory = directory / sanitize_filename(part)
    return directory.is_dir()


def resolve_vault_for_folder(
    explicit: str | None, folder: str, allow_new_folder: bool = False
) -> Path:
    """볼트를 고르되, 그 볼트에 대상 폴더가 실제로 있는지까지 확인한다.

    폴더가 없는데 그냥 저장하면 오류 없이 **새 폴더가 생기고 번호가 1부터 다시**
    매겨진다. 저장은 성공하고 파일도 멀쩡하므로 아무 경고도 남지 않고, 사용자는
    한참 뒤에 "노트가 안 보인다"로 알게 된다. 그래서 여기서 멈춘다.

    - 기억해 둔 볼트에 폴더가 없고 **다른 볼트 한 곳에만** 있으면 그쪽으로 바꾼다.
    - 여러 볼트에 있으면 고르지 않고 멈춘다(어느 쪽인지 기계가 알 수 없다).
    - 어디에도 없으면 멈춘다. 정말 새로 만들 때만 --new-folder 를 붙인다.
    """
    vault = resolve_vault(explicit)
    if not folder or vault_has_folder(vault, folder):
        return vault

    others = [
        v
        for v in detect_vaults()
        if v.resolve() != vault.resolve() and vault_has_folder(v, folder)
    ]

    # --vault 로 직접 지정했으면 그 뜻을 존중해서 다른 볼트로 옮기지 않는다.
    if not explicit and len(others) == 1:
        print(
            f"'{folder}' 폴더가 이 볼트에는 없어서, 그 폴더가 있는 볼트로 바꿔 저장합니다.\n"
            f"  기억된 볼트: {vault}\n"
            f"  실제 저장할 볼트: {others[0]}",
            file=sys.stderr,
        )
        return others[0]

    if allow_new_folder:
        print(
            f"'{folder}' 폴더가 {vault} 에 없습니다. --new-folder 가 있으므로 새로 만듭니다."
            " (번호는 1부터 시작합니다)",
            file=sys.stderr,
        )
        return vault

    lines = [f"'{folder}' 폴더가 저장하려는 볼트에 없습니다: {vault}"]
    if others:
        lines.append("그 폴더가 있는 볼트는 다음과 같습니다. --vault 로 하나를 골라 주세요:")
        lines += [f"  --vault \"{v}\"" for v in others]
    else:
        lines.append("옵시디언에 등록된 어느 볼트에서도 그 폴더를 찾지 못했습니다.")
        lines.append("  폴더 이름의 철자를 확인하거나, --list-vaults 로 볼트를 확인하세요.")
    lines.append("정말 새 폴더를 만들려면 --new-folder 를 붙이세요(번호가 1부터 시작합니다).")
    raise RuntimeError("\n".join(lines))


def _truncate_bytes(text: str, limit: int) -> str:
    """UTF-8 기준 limit 바이트를 넘지 않게 자른다(글자 중간에서 끊기지 않게)."""
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return text
    return encoded[:limit].decode("utf-8", errors="ignore").rstrip()


def sanitize_filename(name: str) -> str:
    """제목을 파일 이름으로 쓸 수 있게 다듬는다."""
    cleaned = re.sub(FORBIDDEN_FILENAME_CHARS, " ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    cleaned = _truncate_bytes(cleaned, MAX_FILENAME_BYTES)
    if not cleaned:
        raise ValueError(f"파일 이름으로 쓸 수 있는 글자가 없습니다: {name!r}")
    return cleaned


def normalize_tag(tag: str) -> str:
    """옵시디언 태그 규칙에 맞게 다듬는다(공백 불가, 앞의 # 제거)."""
    tag = tag.strip().lstrip("#").strip()
    tag = re.sub(r"\s+", "-", tag)
    return re.sub(r"[^\w/\-가-힣]", "", tag)


def _yaml_quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def strip_existing_frontmatter(body: str) -> tuple[str, bool]:
    """본문이 이미 --- 속성 블록으로 시작하면 떼어낸다(속성 블록 중복 방지)."""
    if not body.startswith("---\n"):
        return body, False
    end = body.find("\n---", 4)
    if end == -1:
        return body, False
    return body[end + 4 :].lstrip("\n"), True


def build_frontmatter(
    title: str,
    tags: list[str],
    source: str | None = None,
    extra: dict[str, str] | None = None,
) -> str:
    """옵시디언 속성(프로퍼티) 블록을 만든다."""
    lines = ["---", f"title: {_yaml_quote(title)}"]
    lines.append(f"created: {datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}")
    if tags:
        lines.append("tags:")
        lines.extend(f"  - {tag}" for tag in tags)
    if source:
        lines.append(f"source: {_yaml_quote(source)}")
    for key, value in (extra or {}).items():
        lines.append(f"{key}: {_yaml_quote(value)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


#: 노트 이름 맨 앞의 번호. 구분자는 `-` 말고도 `.`, `_`, 공백을 인정한다.
#: `-` 만 세면 사람이 손으로 만든 `20.옵시디언...` 같은 이름이 안 세어져서,
#: 다음 번호가 20 으로 다시 나오고 번호가 겹친다.
#: 번호는 세 자리까지만 센다 — 위키 폴더에 날짜 이름 노트(`2026-10-30.md`)가 있으면
#: `\d+` 는 2026 을 가장 큰 번호로 읽어 새 노트를 `2027-…` 로 붙였다(2026-10-30, 기록장 #105).
NUMBER_PREFIX_RE = re.compile(r"^(\d{1,3})[-._ ]")


def existing_numbers(directory: Path) -> dict:
    """폴더와 바로 아래 주제 폴더 안 노트들의 `번호 -> [파일 이름]` 표를 만든다.

    위키를 주제별 폴더(`사이트`, `서류웹` …)로 나눠도 번호는 하나로 이어진다(2026-12-21).
    폴더 하나만 세면 주제마다 번호가 1부터 다시 시작한다. `.obsidian` 같은 숨은 폴더는 뺀다.
    """
    found: dict = {}
    if directory.is_dir():
        items = [*directory.glob("*.md"), *directory.glob("[!.]*/*.md")]
        for item in sorted(items, key=lambda p: p.name):
            match = NUMBER_PREFIX_RE.match(item.stem)
            if match:
                found.setdefault(int(match.group(1)), []).append(item.name)
    return found


def next_number(directory: Path, width: int = 2) -> str:
    """폴더 안의 `01-`, `02.`, `03_` 형태 파일을 보고 다음 번호를 계산한다.

    기존 노트가 `01-웹개발-학습로드맵` 처럼 번호로 정리돼 있을 때, 그 순서를
    이어서 붙이기 위한 것이다. 폴더가 없으면 01 부터 시작한다.

    구분자를 `-` 하나로만 보면, 사람이 손으로 붙인 `20.제목` 이나 다른 PC 에서
    동기화로 들어온 이름이 세어지지 않아 같은 번호를 다시 내준다.
    """
    highest = 0
    for number, names in existing_numbers(directory).items():
        highest = max(highest, number)
        for name in names:
            match = NUMBER_PREFIX_RE.match(Path(name).stem)
            if match:
                width = max(width, len(match.group(1)))
    return str(highest + 1).zfill(width)


def warn_duplicate_numbers(directory: Path, out=None) -> list:
    """같은 번호를 쓰는 노트가 둘 이상이면 알린다.

    번호가 겹쳐도 파일은 정상적으로 저장되기 때문에, 알리지 않으면 사용자가
    한참 뒤에야 발견한다(그 전까지는 저장이 성공한 것으로 보인다).
    """
    import sys as _sys
    out = out or _sys.stdout
    dupes = {n: names for n, names in existing_numbers(directory).items() if len(names) > 1}
    for number, names in sorted(dupes.items()):
        print(f"[알림] 번호 {number} 를 쓰는 노트가 {len(names)} 개입니다:", file=out)
        for name in names:
            print(f"         - {name}", file=out)
        print("         번호를 정리하시려면 하나를 다음 번호로 바꿔 주세요.", file=out)
    return sorted(dupes)


def _unique_path(path: Path) -> Path:
    """같은 이름이 있으면 뒤에 2, 3... 을 붙인다."""
    if not path.exists():
        return path
    for number in range(2, 1000):
        candidate = path.with_name(f"{path.stem} {number}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"이름이 겹치는 파일이 너무 많습니다: {path}")


def has_topic_dir(directory: Path, topic: str) -> bool:
    """대상 폴더 안에 `주제` 이름의 폴더가 있는가."""
    return bool(topic.strip()) and (directory / sanitize_filename(topic)).is_dir()


def target_path(
    vault: Path,
    title: str,
    folder: str = "",
    filename: str | None = None,
    date_prefix: bool = False,
    auto_number: bool = False,
    topic: str = "",
) -> Path:
    """볼트 안의 저장 위치를 계산한다(볼트 밖으로 나가지 못하게 막는다).

    topic(노트의 `주제`)과 같은 이름의 폴더가 대상 폴더 안에 이미 있으면 그 안에 넣는다.
    없으면 만들지 않고 대상 폴더에 그대로 넣는다. 번호는 대상 폴더 전체에서 센다.

    폴더 이름이 볼트 폴더 이름과 같으면 그 한 단계는 건너뛴다. 예를 들어
    `바이브코딩-위키` 폴더 자체를 볼트로 열어 둔 사람에게 `--folder 바이브코딩-위키`
    를 그대로 적용하면 `바이브코딩-위키/바이브코딩-위키/` 처럼 같은 이름이 두 번
    겹쳐서, 노트가 엉뚱한 곳에 들어가고 `--auto-number` 도 번호를 1부터 다시 센다.
    """
    if date_prefix and auto_number:
        raise ValueError("--date-prefix 와 --auto-number 는 같이 쓸 수 없습니다.")

    stem = sanitize_filename(filename or title)

    parts = list(Path(folder.replace("\\", "/")).parts) if folder else []
    for part in parts:
        if part in ("..", "/", "."):
            raise ValueError(f"폴더 이름에 쓸 수 없는 값입니다: {folder!r}")

    # 윈도우/맥은 폴더 이름의 대소문자를 구분하지 않으므로 맞춰서 비교한다.
    if parts and sanitize_filename(parts[0]).casefold() == vault.name.casefold():
        print(
            f"볼트 폴더 이름이 이미 '{vault.name}' 라서, 그 아래에 같은 이름의 폴더를"
            " 또 만들지 않고 볼트 바로 밑에 저장합니다.",
            file=sys.stderr,
        )
        parts = parts[1:]

    directory = vault
    for part in parts:
        directory = directory / sanitize_filename(part)

    if date_prefix:
        stem = f"{datetime.now().strftime('%Y-%m-%d')} {stem}"
    elif auto_number:
        stem = f"{next_number(directory)}-{stem.lstrip('-')}"

    if has_topic_dir(directory, topic):
        directory = directory / sanitize_filename(topic)

    path = directory / f"{stem}.md"
    if not path.resolve().parent.is_relative_to(vault):
        raise ValueError(f"볼트 바깥에는 저장할 수 없습니다: {path}")
    return path


def save_note(
    body: str,
    title: str,
    vault: Path | str | None = None,
    folder: str = "",
    tags: list[str] | None = None,
    source: str | None = None,
    filename: str | None = None,
    mode: str = "new",
    date_prefix: bool = False,
    auto_number: bool = False,
    frontmatter: bool = True,
    extra: dict[str, str] | None = None,
    dry_run: bool = False,
    allow_new_folder: bool = False,
) -> Path:
    """볼트에 노트 하나를 저장하고 저장된 경로를 돌려준다.

    mode: new(겹치면 새 이름) / overwrite(덮어쓰기) / append(기존 파일 뒤에 붙이기)
    """
    if mode not in ("new", "overwrite", "append"):
        raise ValueError(f"mode 는 new, overwrite, append 중 하나여야 합니다: {mode}")

    vault_path = (
        vault
        if isinstance(vault, Path)
        else resolve_vault_for_folder(vault, folder, allow_new_folder)
    )
    path = target_path(vault_path, title, folder, filename, date_prefix, auto_number,
                       topic=(extra or {}).get("주제", ""))

    body = body.strip()
    if not body:
        raise ValueError("저장할 본문이 비어 있습니다.")

    stripped, had_frontmatter = strip_existing_frontmatter(body)
    if had_frontmatter and frontmatter:
        print("본문 앞에 있던 속성(---) 블록은 새로 만든 것으로 바꿨습니다.", file=sys.stderr)
        body = stripped

    if mode == "append" and path.exists():
        content = path.read_text(encoding="utf-8-sig").rstrip() + "\n\n---\n\n" + body + "\n"
    else:
        if mode == "new":
            path = _unique_path(path)
        head = ""
        if frontmatter:
            head = build_frontmatter(
                title, [normalize_tag(t) for t in (tags or []) if normalize_tag(t)],
                source, extra,
            )
        content = head + body + "\n"

    if dry_run:
        print(f"[미리보기] 저장할 위치: {path}", file=sys.stderr)
        print(content)
        return path

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="옵시디언 볼트에 마크다운 노트 저장")
    parser.add_argument("--title", help="노트 제목(파일 이름이 된다)")
    parser.add_argument(
        "--set-vault",
        metavar="경로",
        help="볼트 경로를 기억해 두고 끝낸다(한 번만 하면 어느 폴더에서든 저장 가능)",
    )
    parser.add_argument("--folder", default="", help="볼트 안의 하위 폴더 (예: '유튜브 요약')")
    parser.add_argument("--tags", default="", help="태그 (쉼표 구분, 예: 유튜브,요약)")
    parser.add_argument("--source", default="", help="출처 링크")
    parser.add_argument("--vault", default="", help="볼트 폴더 경로 (기본: OBSIDIAN_VAULT)")
    parser.add_argument(
        "--file",
        type=Path,
        help="본문이 들어 있는 파일 (권장). 없으면 표준입력을 읽지만, 윈도우에서 파이프로"
        " 넘긴 한글은 깨진다",
    )
    parser.add_argument("--filename", help="파일 이름을 제목과 다르게 쓰고 싶을 때")
    parser.add_argument(
        "--mode",
        default="new",
        choices=["new", "overwrite", "append"],
        help="이름이 겹칠 때: new=새 이름, overwrite=덮어쓰기, append=뒤에 붙이기",
    )
    parser.add_argument("--date-prefix", action="store_true", help="파일 이름 앞에 날짜 붙이기")
    parser.add_argument(
        "--auto-number",
        action="store_true",
        help="폴더의 기존 번호를 이어서 `17-` 처럼 앞에 붙이기",
    )
    parser.add_argument(
        "--list-vaults", action="store_true", help="옵시디언에 등록된 볼트를 찾아서 보여주기"
    )
    parser.add_argument(
        "--new-folder",
        action="store_true",
        help="--folder 가 볼트에 없어도 새로 만든다(번호가 1부터 시작한다). 기본은 멈춤",
    )
    parser.add_argument(
        "--prop",
        action="append",
        default=[],
        metavar="이름=값",
        help="속성(프로퍼티)을 더 넣는다. 여러 번 쓸 수 있다 (예: --prop \"요약=한 줄\" --prop \"주제=사이트\")",
    )
    parser.add_argument("--no-frontmatter", action="store_true", help="속성(---) 블록 없이 저장")
    parser.add_argument("--dry-run", action="store_true", help="저장하지 않고 결과만 보여주기")
    args = parser.parse_args()

    load_env_file()

    if args.list_vaults:
        detected = detect_vaults()
        if not detected:
            print(
                "옵시디언 설정에서 볼트를 찾지 못했습니다.\n"
                "옵시디언을 한 번 실행한 뒤 다시 시도하거나, 경로를 직접 알려주세요.",
                file=sys.stderr,
            )
            return 1
        print("찾은 볼트 (맨 위가 지금 열려 있거나 가장 최근에 연 볼트):")
        for index, vault in enumerate(detected, 1):
            print(f"  {index}. {vault}")
        print("\n이 중 맨 위 볼트를 계속 쓰려면:")
        print("  python obsidian_save.py --set-vault auto")
        return 0

    if args.set_vault:
        try:
            config = save_vault_config(args.set_vault)
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        print(f"볼트 경로를 기억했습니다: {config.read_text(encoding='utf-8')}")
        print(f"(설정 파일: {config})")
        return 0

    if not args.title:
        print("--title 이 필요합니다. (예: --title \"노트 제목\")", file=sys.stderr)
        return 1

    body = args.file.read_text(encoding="utf-8-sig") if args.file else sys.stdin.read().lstrip("\ufeff")

    extra: dict[str, str] = {}
    for item in args.prop:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            print(f"--prop \uc740 \uc774\ub984=\uac12 \ubaa8\uc591\uc774\uc5b4\uc57c \ud569\ub2c8\ub2e4: {item}", file=sys.stderr)
            return 1
        extra[key.strip()] = value.strip()

    try:
        path = save_note(
            body=body,
            title=args.title,
            vault=args.vault or None,
            folder=args.folder,
            tags=[t for t in args.tags.split(",") if t.strip()],
            source=args.source or None,
            filename=args.filename,
            mode=args.mode,
            date_prefix=args.date_prefix,
            auto_number=args.auto_number,
            frontmatter=not args.no_frontmatter,
            extra=extra or None,
            dry_run=args.dry_run,
            allow_new_folder=args.new_folder,
        )
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if not args.dry_run:
        print(f"저장 완료: {path}")
        if args.auto_number:
            # 번호를 자동으로 붙였을 때만: 같은 번호가 둘 이상이면 지금 알린다.
            # 알리지 않으면 저장은 성공한 것으로 보이고, 겹침은 한참 뒤에 발견된다.
            # 주제 폴더에 넣었으면 한 단계 위(위키 전체)에서 본다.
            topic = extra.get("주제", "").strip()
            in_topic = bool(topic) and path.parent.name == sanitize_filename(topic)
            base = path.parent.parent if in_topic else path.parent
            warn_duplicate_numbers(base)
            # 앞 노트의 가장 큰 번호를 같이 찍는다 — 새 번호가 그 +1 인지 눈으로 맞춰 볼 수 있게.
            others = {n: [x for x in names if x != path.name]
                      for n, names in existing_numbers(base).items()}
            others = {n: names for n, names in others.items() if names}
            if others:
                top = max(others)
                print(f"앞 노트의 가장 큰 번호: {top} ({others[top][0]})")
    return 0


def _force_utf8_output() -> None:
    """콘솔이 UTF-8 이라고 가정하지 않는다.

    윈도우 기본 콘솔은 cp949 라서, 한글 안내문을 그냥 print 하면 `??` 나 `□` 로
    깨진다. 안내문을 읽는 쪽이 사람이든 에이전트든, 깨진 안내문은 안내문이
    없는 것과 같다 — "화면만 깨졌고 저장은 정상"인지는 파일을 따로 열어 봐야만
    알 수 있게 된다.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


if __name__ == "__main__":
    _force_utf8_output()
    raise SystemExit(main())
