# RepoDNA Dokümantasyon Merkezi

> **Diller:** [English](./README.md) | **Türkçe**

Değişiklik yapmadan önce kod tabanınızı anlayın. RepoDNA; geliştiriciler ve yapay zeka kodlama ajanları (AI coding agents) için açık kaynaklı, yerel odaklı (local-first) bir mimari ve kod zekası platformudur. Analiz edilen hedef repository kodunu **asla çalıştırmaz**.

---

## Hızlı Başlangıç

```bash
pip install repodna-engine
repodna start --open-browser
```

> **Paket Adı Notu:** PyPI üzerindeki `repodna` paketi ilgisiz bir üçüncü taraf projeye aittir. Her zaman `pip install repodna-engine` komutunu kullanın (Python içinde `import repodna` ve terminalde `repodna` CLI komutu korunur).

| Rehber | Açıklama |
| :--- | :--- |
| [Ana README](../README.md) | Ürün özeti, PyPI ve VS Code Marketplace kurulumu, doğrulanmış benchmark sonuçları |
| [Birleşik Kurulum Rehberi](./ecosystem/INSTALLATION.md) | PyPI (`repodna-engine`), VS Code Marketplace (`Cihanak1.repodna-vscode`), GitHub Action, Docker ve MCP kurulumu |
| [Tekrarlanabilir Demo Çalışma Alanı](../demo/README.md) | Hazır çoklu-repository (multi-repo) demo çalışma alanını yerel olarak çalıştırma |
| [Katkı Rehberi (CONTRIBUTING)](../CONTRIBUTING.md) | Geliştirme ortamı kurulumu, test komutları ve mühendislik kuralları |
| [İlk Katkı Görevleri (Good First Issues)](./GOOD-FIRST-ISSUES.md) | İlk kez katkı yapacak geliştiriciler için kapsamı net başlangıç görevleri |

---

## Temel Platform Rehberleri

### Workstation Arayüzü ve Mimari Analiz
- [Workstation Bilgi Mimarisi](./workstation/INFORMATION-ARCHITECTURE.md) — 7 alanlı Activity Rail, birleşik bulgu tablosu, Rapor Merkezi, TR/EN yerelleştirme ve tema desteği
- [Architecture Guardian (ADR-002)](./design/ADR-002-ARCHITECTURE-GUARDIAN.md) — Bildirimsel mimari sözleşmeleri ve döngüsel bağımlılık (circular dependency) tespiti
- [Performans Motoru (ADR-003)](./design/ADR-003-PERFORMANCE-ENGINE.md) — Artımlı önbellekleme, içerik özetleme ve bellek sınırları
- [Canlı Mimari Motoru (ADR-004)](./design/ADR-004-LIVE-ARCHITECTURE-ENGINE.md) — İsteğe bağlı yerel dosya izleme ve SSE akışı
- [Derin Kod Zekası (ADR-005)](./design/ADR-005-DEEP-CODE-INTELLIGENCE.md) — Karmaşıklık analizi, Winnowing kopya kod tespiti, kullanılmayan kod adayları, statik test eşleme ve SARIF 2.1.0 dışa aktarma

### AI Ajan Zekası ve 47 Salt-Okunur MCP Aracı
- [AI Ajan Mimarisi](./agent/ARCHITECTURE.md) — Deterministik Türkçe/İngilizce görev yerelleştirme ve imza-öncelikli repository haritaları
- [MCP Protokol Referansı](./agent/MCP-PROTOCOL.md) — Araç profilleri (`minimal`, `architecture`, `code-intelligence`, `full`) ve istemci yapılandırması
- [Bağlam Derleyici ve Token Bütçeleri](./agent/CONTEXT-COMPILER.md) — `exact` ve `estimated` tokenizer şeffaflığı ile delta paketleri
- [Değişiklik Öncesi/Sonrası Doğrulama](./agent/CHANGE-PREFLIGHT.md) — Kod değişikliği öncesi ve sonrası salt-okunur etki analizi

### Çoklu-Repository (Multi-Repo) Zekası
- [Multi-Repository Mimarisi](./multi-repo/ARCHITECTURE.md) — `repodna-workspace.yml` federasyonu, OpenAPI 3.0/3.1 yapısal uyumluluk ve repo-arası etki analizi

### Geliştirici Ekosistemi
- [PyPI Dağıtımı (`repodna-engine`)](./ecosystem/PYPI.md) — Doğrulanmış PyPI paketi ve sürüm bilgileri
- [VS Code Eklentisi (`Cihanak1.repodna-vscode`)](./ecosystem/VSCODE.md) — VS Code Marketplace kurulumu, 6 kenar çubuğu görünümü ve Workspace Trust koruması
- [GitHub Action Entegrasyonu](./ecosystem/GITHUB-ACTION.md) — CI süreçlerinde mimari ve kalite kapıları
- [Docker Dağıtımı](./ecosystem/DOCKER.md) — Kök-olmayan (non-root) ve salt-okunur konteyner kurulumu

---

## Güvenlik, Benchmark ve Sürüm Kayıtları

- [Güvenlik Politikası](../SECURITY.md) ve [Tehdit Modeli (`v1.0`)](./release/THREAT-MODEL.md) — Sıfır kod çalıştırma (zero-execution) ilkesi ve açık sınırlar
- [Genel API Dondurma (`v1.0.0`)](./release/PUBLIC-API-FREEZE.md) — Kararlı CLI, HTTP ve MCP sözleşmeleri
- [Benchmark Raporu](./benchmarks/BENCHMARK_REPORT.md) ve [Ham Benchmark Verileri](../benchmarks/results/) — Tekrarlanabilir performans, erişim, çekimserlik (abstention) ve 60 dakikalık kararlılık ölçümleri
- [Değişiklik Günlüğü (CHANGELOG)](../CHANGELOG.md) — `v1.0.1` dahil tüm sürüm geçmişi
