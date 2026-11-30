# RepoDNA v1.0.1 — LinkedIn Duyuru Taslağı (TR) [OTOMATİK PAYLAŞILMADI]

Açık kaynak olarak geliştirdiğim **RepoDNA v1.0.1** (Güvenlik & Güvenilirlik Güncellemesi) GitHub Releases üzerinde yayında.

**RepoDNA**, analiz edilen hedef kod tabanının hiçbir satırını çalıştırmadan çalışan, yerel öncelikli (local-first) bir mimari analiz, derin kod kalitesi, çoklu depo (multi-repository) ve AI ajan bağlam (MCP) platformudur:

- **9 Dil Tree-sitter Statik Analiz:** Python, TypeScript, JavaScript, Go, Rust, C#, Java, C ve C++ üzerinde bağımlılık grafı, döngü tespiti, karmaşıklık odakları, klon tespiti ve SARIF 2.1.0 dışa aktarımı.
- **AI Ajanlar İçin 47 Salt-Okunur MCP Aracı:** Göreve özel bağlam paketleme (tahmini yerel tokenizer ile; v1.0.1 held-out değerlendirmede `%91.67` File Recall@5 ve `%86.67` negatif görev abstention), artımlı bağlam genişletme ve salt-okunur preflight/postflight kontrolü.
- **Çoklu Depo İstihbaratı (`repodna-workspace.yml`):** Pallets (`402` dosya, `N=2` beyan edilen paket kenarı) ve Encode (`205` dosya, `N=1` kenar) OSS depolarında doğrulanmış paket kenarları ve sıcak önbellek yeniden kullanımı.
- **v1.0.1 Güvenlik & Tedarik Zinciri Sertleştirmesi:** Bağımsız kod denetiminde tespit edilen `15` güvenlik bulgusu kapatıldı — workspace `allowed_roots` izolasyonu, symlink/hassas dosya korumaları, merkezi secret redaction, başlatma başına yerel API oturum doğrulaması (`HttpOnly; SameSite=Strict`), VS Code HMAC-SHA256 handshake doğrulaması, alias-kapalı sınırlı YAML, yapısal ReDoS koruması, SHA-pinned GitHub Actions, `0` CVE (`pip-audit` + `npm audit`) ve geçişli CycloneDX 1.5 SBOM (`68` bileşen).

**Şeffaf Sınırlar:** Statik analiz, derleyici veya çalışma zamanı test kapsamının yerini almaz; harici AI ajan A/B çalışması yürütülmemiştir; harici kayıtlar (PyPI `repodna-engine`, VS Code Marketplace, GHCR) henüz yayınlanmamış olup doğrulanmış kurulum dosyaları GitHub Releases üzerinde SHA-256 özetleriyle sunulmaktadır.

Repository & Release: https://github.com/Cihanak1/RepoDNA/releases/tag/v1.0.1
