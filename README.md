# scofe97

Kubernetes 운영, ArgoCD GitOps, CI/CD 표준화, 관측성(Observability), 온프레미스 인프라 트러블슈팅에 집중하는 DevOps · SRE 엔지니어(CKA)입니다.

## Core Focus

- **Kubernetes & GitOps**: Kubernetes · ArgoCD · Helm · Istio · PodSecurity
- **CI/CD & Registry**: Jenkins · Harbor · Kaniko · Gradle Jib · Bazel
- **Observability & Infra**: Prometheus · PromQL · Alertmanager · Grafana Alloy · Terraform · Linux
- **Languages**: Go · Java · Python · Shell

## Featured Repositories

| 저장소 | 스택 | 설명 |
|---|---|---|
| **[StudyLab](https://github.com/scofe97/StudyLab)** | Go · Terraform · Bazel | 직접 구현하고 깨뜨려 보며 검증하는 인프라·네트워크·Kubernetes 실습 모노레포 |
| **[StudyWrite](https://github.com/scofe97/StudyWrite)** | Markdown | 원리와 트러블슈팅을 설명 가능한 문서와 SVG 도식으로 정리하는 기술 지식 아카이브 |

### StudyLab 주요 랩

- [`k8s/gcp-lab-infra`](https://github.com/scofe97/StudyLab/tree/main/k8s/gcp-lab-infra) — GCP 4VM Terraform 모듈 (IAP SSH · Air-gap 전환 · Spot · 자동종료 타이머)
- [`net/podwire`](https://github.com/scofe97/StudyLab/tree/main/net/podwire) — 패킷 결정 경로를 flow 로그로 관측하는 학습용 Kubernetes CNI
- [`net/learning-coredns`](https://github.com/scofe97/StudyLab/tree/main/net/learning-coredns) — 사내 DNS 장애 7종 재현 및 `dig` 진단 랩
- [`net/npg`](https://github.com/scofe97/StudyLab/tree/main/net/npg) — Go 네트워크 프로그래밍·프록시 구현 및 ADR 19편

### StudyWrite 주요 진입점

- [`write/troubleshooting/`](https://github.com/scofe97/StudyWrite/tree/main/write/troubleshooting) — 장애 사례집 및 진단 드릴
- [`write/08_cloud/`](https://github.com/scofe97/StudyWrite/tree/main/write/08_cloud) · [`write/07_devops/`](https://github.com/scofe97/StudyWrite/tree/main/write/07_devops) · [`write/02_os/`](https://github.com/scofe97/StudyWrite/tree/main/write/02_os) — Kubernetes · DevOps · OS/네트워크 정본 문서
- [`write/README.md`](https://github.com/scofe97/StudyWrite/blob/main/write/README.md) — 전체 카테고리 및 분야별 키워드 지도

## Working Principles

- **근거 우선 진단**: 추측이나 경험칙에 기대지 않고 패킷 캡처, 커널 상태, 메트릭과 로그 같은 실측 근거로 원인을 규명합니다.
- **재현 가능한 선언형 운영**: 일회성 수동 조치는 선언형 코드와 자동화 파이프라인으로 옮겨 누구든 같은 결과를 재현할 수 있게 만듭니다.
- **설명 가능한 기록**: 해결한 장애와 익힌 원리는 시간이 지나도 그대로 다시 검증할 수 있는 문서와 도식으로 남깁니다.
