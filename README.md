# book2md

> **닫음 (2026-12-18).** 2026-07-25 이후 작업 없음. 다시 열 조건: 변환할 책이 생길 때.

PDF 서적(텍스트본/스캔본, 한국어·영어)을 Markdown으로 변환하는 개인용 CLI 도구.

- 추출 엔진: [marker-pdf](https://github.com/datalab-to/marker) — 레이아웃 인식 + Surya OCR 내장. 텍스트본/스캔본을 하나의 파이프라인으로 처리하며, 헤딩 레벨·각주·표·LaTeX 수식을 구조화해서 추출.
- 출력 세 가지:
  - `data/output/<book-slug>/full.md` — 보관·읽기용 정리된 Markdown
  - `data/output/<book-slug>/tts/{n:02d}_{chapter}.txt` — 챕터별 TTS용 평문 (마크다운 문법·각주·수식 제거). 첫 줄은 목차에서 가져온 챕터 제목. [rainvoice](../rainvoice) Narrate 탭에 한 챕터씩 붙여넣어 사용.
  - `data/output/<book-slug>/audiobook.md` — 위 챕터들을 `# 제목` 헤딩 하나씩 붙여 이어붙인 단일 파일. rainvoice Audiobook 탭에 통째로 넣는 용도.

  **`full.md`를 rainvoice에 넣지 말 것.** marker의 헤딩 레벨은 챕터 경계로 쓸 수 없다(아래 "알려진 제약") — 실측상 정답 25챕터인 책이 70챕터로 잘린다. 챕터 경계 정보는 PDF 목차에 있고, `audiobook.md`가 그걸 반영한 결과물이다.

## 설치

```bash
uv sync
```

## 사용법

```bash
uv run book2md convert data/input/my-book.pdf --lang en
uv run book2md convert data/input/한국어책.pdf --lang ko --no-tts
```

- `--lang {en,ko}`: marker 자체에는 전달되지 않음(marker-pdf 1.10.1 `marker_single --help`에 언어 플래그가 없음 — Surya OCR이 완전 자동 언어감지). `--tts` 기본값을 정하는 용도로만 쓰임.
- `--tts` / `--no-tts`: TTS용 평문 챕터 분할 생성 여부 (기본값: `--lang en`이면 켜짐, `ko`면 꺼짐)
- `--out DIR`: 출력 루트 디렉터리 (기본 `data/output`)
- `--repair` / `--no-repair`: marker가 버린 텍스트를 PDF 텍스트 레이어에서 복원 (기본 켜짐). 아래 "알려진 제약" 참고. `--pages` 부분 변환에서는 대조 대상이 안 맞아 자동으로 건너뛴다.
- `--split {toc,heading}`: 챕터 경계를 찾는 방식 (기본 `toc`).
  - `toc` — 책 자체의 링크된 목차(`[제목](#page-N-0)` → 본문 `<span id="page-N-0">`)로 자른다. 목차가 없으면 자동으로 `heading` 방식으로 폴백하며, 그 사실을 터미널에 출력한다.
  - `heading` — 헤딩 레벨로 자른다(아래 `--chapter-level`). 목차가 있어도 강제로 이 방식을 쓰고 싶을 때.
- `--chapter-level N`: 챕터 경계로 볼 헤딩 레벨 (기본 1, 즉 `#`). `heading` 방식일 때만 유효.
- `--min-chapter-words N`: 이보다 짧은 챕터는 다음 챕터로 병합(기본 100). `heading` 방식일 때만 유효 — 목차 항목·중복 표지·조각난 제목처럼 레이아웃 감지가 잘못 잡아낸 "가짜 챕터"를 걸러내는 용도.
- `--pages RANGE`: 전체가 아니라 지정한 페이지만 변환(0-indexed, marker 자체 문법 — `"12"`, `"5-10"`, `"0,5-10,20"`). 결과는 `data/output/<book-slug>/pages_<range>/`에 따로 쓰여서 전체 변환 결과(`full.md`/`tts/`)를 덮어쓰지 않음. 특정 챕터만 다시 확인하거나 빠르게 테스트할 때 유용.

변환하면 터미널에 감지된 헤딩 아웃라인과 실제로 쓰인 분할 방식이 출력된다. 목차 방식이 쓰였으면 그대로 두면 되고, 헤딩 방식으로 폴백했는데 챕터가 기대한 레벨에서 안 갈렸으면(`tts/01_full.txt` 하나만 나옴) `--chapter-level 2`로 다시 실행할 것 — **marker는 책 제목을 H1, 실제 챕터를 H2로 매기는 경우가 흔하다.**

## 알려진 제약

- `marker_single`은 `--mode fast`로 고정 호출하고, Surya의 OCR 백엔드를 `local_agent`(`/home/hanma/AI-workspace/local_agent`)에 이미 빌드돼 있는 CUDA `llama-server`로 돌린다(`SURYA_INFERENCE_BACKEND=llamacpp`). GPU 호스트에서 marker 기본값(`balanced` 모드, 그리고 `fast` 모드라도 실제 OCR이 필요한 페이지)은 Surya 추론을 Docker 컨테이너(NVIDIA 컨테이너 런타임 필요)로 띄우려 하는데, 이 머신엔 `nvidia-container-toolkit`이 없어 실패한다(`docker: unknown or invalid runtime name: nvidia`). `local_agent`의 llama-server를 재사용하면 Docker 없이 실제 GPU OCR이 동작한다(실측: 프롬프트 처리 속도 ~2500-3900 tok/s, CPU가 아닌 GPU 추론임을 확인). 이 바이너리가 없으면 자동으로 원래 Docker 경로로 폴백해서 그 에러를 그대로 낸다.
- **marker는 일부 페이지의 마지막 텍스트 블록을 조용히 버린다.** `The Psychology of Money`(242p, 텍스트본) 실측: 7줄이 사라졌고 7건 전부 해당 페이지의 마지막 줄이었다. `--mode balanced`는 같은 페이지에서 더 나쁘다 — `Layout inference failed ... leaving page empty` 경고를 내며 페이지를 통째로 비운다(그리고 이 머신에선 Docker/nvidia 런타임이 없어 llamacpp 백엔드를 강제해야 겨우 돌아간다). 그래서 `fast` + 복원이 유일하게 동작하는 조합이다.
  - `book2md/repair.py`가 PDF 텍스트 레이어(`pypdfium2`)와 대조해 사라진 줄을 찾고, **같은 페이지의 직전 줄**을 기준으로 위치를 특정해 되살린다. 직전 줄이 `full.md`에 정확히 한 번 나올 때만 삽입하므로 위치를 추측하지 않는다. 특정 실패 시 삽입하지 않고 경고를 출력한다(실측 7건 전부 위치 유일 확정, 복원 후 재대조 유실 0).
  - 복원한 줄은 marker와 같은 방식으로 이스케이프해서 넣는다(`$` → `\$`). 안 하면 TTS 단계에서 통화 두 개가 수식으로 오인돼 사이 본문이 지워진다.
  - 이 검사는 **갓 추출된 출력**을 대상으로 한다. `full.md`를 손으로 고친 뒤 다시 돌리면 재추출로 수정이 덮어써진다(원래도 그렇다).
  - 스캔본(텍스트 레이어 없음)은 대조할 원본이 없어 검사를 건너뛰고 그 사실을 출력한다.
  - PDF 텍스트 레이어 자체가 손상된 경우는 복원할 수 없다(실측: `frog-toad.pdf` p34가 `He had fallen asleeh1. A Lost Button` — PDF가 그렇게 들어 있고 marker는 충실히 재현한 것. 이런 건 `full.md`를 손으로 고쳐야 하고 재변환 시 사라진다).
- **레이아웃 기반 헤딩 감지는 챕터 분할에 쓸 만큼 일관되지 않다.** marker의 헤딩 레벨은 폰트 크기 추정이라 같은 책 안에서 실제 챕터가 H1/H3/H2에 뒤죽박죽 배정되고, 챕터 본문 속 소제목이 H1으로 잡히며, 챕터 번호와 제목이 별개 헤딩으로 쪼개진다(`# 4.` + `## Confounding Compounding`). 그래서 `--chapter-level`을 뭘로 줘도 깨끗하게 안 갈린다 — 이게 `--split toc`가 기본값인 이유.
- 챕터 제목도 marker가 제각각으로 쪼개 놓는다(`# 19.` + `# All` + `# Together` + `# Now`, 또는 헤딩 없이 볼드 4줄). 목차 제목을 알고 있으므로 앞줄을 하나씩 누적해 목차 제목과 일치하는 지점까지를 제목 블록으로 보고 지운 뒤, 목차 제목을 다시 얹는다. 일치점을 못 찾으면 아무것도 지우지 않고 경고를 출력한다 — 제목이 두 번 낭독될 뿐 본문은 온전하다(실측: 인쇄면에 제목이 아예 없는 판권지 1개만 해당).
- 목차 분할은 링크된 목차가 있어야 동작한다. 목차의 각 항목이 본문 앵커로 연결돼 있어야 하며(`The Psychology of Money` 실측: 목차 25개 ↔ 본문 앵커 25개, 완전 일치), 없으면 헤딩 방식으로 폴백한다. 목차 첫 항목 이전의 앞부속(표지·헌사·목차 자체)은 챕터가 아니므로 버려진다. 목차에는 있는데 본문 앵커가 없는 항목은 자기 챕터를 못 갖고 앞 챕터에 흡수되며, 그 제목들을 경고로 출력한다.
- 헤딩 방식으로 폴백했을 때는 위 오검출이 그대로 나타난다. `--min-chapter-words`(기본 100)로 걸러내며, 실측상 노이즈는 1~80단어, 실제 챕터 본문은 250단어 이상으로 뚜렷이 구분됐다. 필터링 후에도 챕터 제목이 지저분한 경우(예: "4." 같은 숫자만 남는 경우)는 남을 수 있음 — 파일명이 안 예쁠 뿐 본문 내용은 온전함.
- LaTeX 수식은 TTS 평문 단계에서 통째로 제거된다(문학/비문학 도서 위주라 가정). 통화 표기는 marker가 `\$`로 이스케이프해 주므로 수식과 구분되며, 이스케이프는 마지막 단계에서 해제한다.
- 표는 TTS 평문 단계에서 행 단위로 삭제된다 — 낭독할 수 없기 때문. 다만 기술서에서는 양이 커서(실측: `Quantitative Trading` 244행 27,396자, 본문의 약 4%) 삭제한 행 수와 글자 수를 변환 시 출력한다. 표에 내용이 실려 있는 책이면 `full.md`를 따로 볼 것.

## 큰 스캔본 책 변환이 오래 걸리거나 중간에 끊길 때

전량 스캔본 책은 페이지당 OCR이 필요해 시간이 걸린다(실측 페이지당 약 7~8초 — 200페이지대 책은 20~30분). 터미널에서 직접 돌리면 그냥 끝까지 도니 보통은 문제 없음. 그런데도 특정 환경(예: 세션이 자주 재시작되는 샌드박스 등)에서 중간에 계속 끊긴다면, `--pages`로 구간을 나눠서 여러 번 돌리고 결과를 합치는 수동 우회가 가능하다. 이게 자주 필요해지면 자동 청크 분할 기능(예: `--chunk-pages N`)을 추가하는 걸 고려할 것 — 지금은 실제로 필요해지기 전까지는 보류.

## 범위

이 저장소는 PDF → Markdown/TTS텍스트 변환까지만 담당한다.
