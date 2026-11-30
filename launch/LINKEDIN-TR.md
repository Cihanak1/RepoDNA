# LinkedIn Gönderisi Taslağı (TR — Yayınlamadan Önce Kullanıcı Onayı Gereklidir)

Uzun süredir yapay zekâ destekli geliştirme süreciyle inşa ettiğim açık kaynak projem **RepoDNA v1.0.0**'ı GitHub üzerinde yayınladım.

Amacım basit ama pratikte zor bir problemi çözmekti: Geliştiricilerin ve AI coding agent'ların büyük kod tabanlarının mimarisini, kod kalitesini ve çoklu depo (multi-repository) bağımlılıklarını **hedef kodu hiç çalıştırmadan, tamamen yerel (local-first) ve kanıta dayalı** şekilde anlayabilmesi.

Bu süreçte beni en çok zorlayan gerçek mühendislik problemleri ve çözümler:
- **SQLite cross-process önbellek güvenliği:** Birden fazla süreç aynı WAL veritabanına erişirken operational hataları gerçek bozulmadan (corruption) ayırmak ve güvenli kilit protokolü kurmak.
- **9 dilli Tree-sitter AST analizi:** Python, TypeScript, JavaScript, Go, Rust, C#, Java, C ve C++ için sınırlandırılmış derinlikle karmaşıklık, kopya kod (Winnowing), muhafazakâr kullanılmayan kod adayları ve statik test ilişkileri.
- **Çoklu depo ve OpenAPI uyumluluk analizi:** Gerçek açık kaynak Pallets (`MarkupSafe` + `Jinja2` + `Flask`, 402 dosya) ve Encode (`HTTPCore` + `HTTPX`, 205 dosya) depolarında `1.0000` precision/recall ile çapraz bağımlılık ve etki yayılımı doğrulaması; remote `$ref` SSRF koruması.
- **Geliştirici ekosistemi:** 47 salt-okunur MCP aracı, yerel React Workstation UI'ı wheel içine paketlenmiş kurulum, gerçek Electron VS Code Extension Host üzerinde doğrulanmış VS Code eklentisi, Composite GitHub Action ve non-root Docker imajı.

Her aşamada dürüstlük ilkesine sadık kaldık: Statik analiz çalışma zamanı testlerinin yerini almaz, tahmini bağlam token'ları gerçek LLM faturalandırma token'ı değildir ve harici bir ajan A/B üretkenlik çalışması yapılmadı.

İncelemek, denemek veya geri bildirim vermek isterseniz:
GitHub: https://github.com/Cihanak1/RepoDNA
v1.0.0 Release (Wheel, SDist, VSIX, CycloneDX SBOM & SHA256SUMS): https://github.com/Cihanak1/RepoDNA/releases/tag/v1.0.0

#SoftwareEngineering #OpenSource #StaticAnalysis #DeveloperTools #MCP #Architecture
