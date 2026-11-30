# park-skills — 자동으로 만든 스킬 묶음

**이 폴더의 `skills/` 는 사본입니다. 여기서 직접 고치지 마세요.** 다음에 묶음을 다시 만들 때 덮어씁니다.

클로드 계정(claude.ai)에 스킬을 손으로 올리지 않으려고 만든 묶음입니다(2026-12-01).
클로드의 "플러그인" 화면에서 이 저장소를 마켓플레이스로 한 번 추가해 두면, 이 폴더가 바뀔 때 계정에 저절로 반영됩니다.

## 원본 자리

| 스킬 | 원본 |
|---|---|
| `foodbell-site-dev` · `webapp-testing` · `task-observer` | `C:\galleypark\.claude\skills\` (깃허브 `-foodbell-site`) |
| `vibe-coding-save` · `vibe-coding-review` | 이 저장소의 `.claude\skills\` |

## 다시 만드는 법

원본 스킬을 고친 뒤 한 번 돌립니다. 내용이 바뀐 스킬만 복사하고 묶음 판 번호를 하나 올립니다.

```
python -X utf8 C:/dev/vibe-study/tools/skill-market-build.py
python -X utf8 C:/dev/vibe-study/tools/skill-market-build.py --check
```

둘째 줄은 고치지 않고 원본과 다른 곳만 알려 줍니다.
