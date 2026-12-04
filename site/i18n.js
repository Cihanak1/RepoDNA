/**
 * RepoDNA — Lightweight Bilingual Internationalization (EN / TR)
 * Zero dependencies, deterministic dictionaries, safe localStorage access,
 * shareable ?lang=en|tr URLs, and non-disruptive live language switching.
 */
(function () {
  "use strict";

  const STORAGE_KEY = "repodna-lang";
  const SUPPORTED = new Set(["en", "tr"]);

  const DICT = {
    en: {
      "meta.title": "RepoDNA — Local-First Architecture & Code Intelligence",
      "meta.description":
        "Understand your codebase before you change it. Open-source, local-first architecture and code intelligence for developers and AI coding agents — with zero execution of analyzed target repository code.",
      "a11y.primaryNav": "Primary",
      "a11y.mobileNav": "Mobile navigation",
      "a11y.langSwitch": "Language selector",
      "a11y.themeToggle": "Switch color theme",
      "a11y.menuToggle": "Toggle navigation menu",
      "a11y.langAnnounce": "Language switched to English.",
      "nav.product": "Product",
      "nav.docs": "Docs",
      "nav.github": "GitHub",
      "nav.install": "Install",
      "nav.workflows": "Workflows",
      "nav.sampleGraph": "Sample Graph",
      "nav.benchmarks": "Benchmarks",
      "nav.docsEn": "Docs (EN)",
      "nav.docsTr": "Dokümantasyon (TR)",
      "theme.dark": "Dark",
      "theme.light": "Light",

      "hero.kicker": "Local-first · Zero target code execution · MIT",
      "hero.title": "Understand your codebase before you change it.",
      "hero.lead":
        "Static architecture graphs, code quality evidence, and 47 read-only MCP tools for developers and AI coding agents — running strictly on your machine.",
      "hero.installBtn": "Install repodna-engine",
      "hero.docsLink": "Documentation",
      "hero.copy": "Copy",
      "hero.copied": "Copied",

      "helix.ariaLabel":
        "Interactive illustrative 3D double helix sculpture composed of monospace source code characters. Use arrow keys to rotate, Space to pause or resume, and R to reset view.",
      "helix.caption": "Illustrative 3D code sculpture · Drag or arrow keys",
      "helix.pause": "Pause",
      "helix.resume": "Resume",
      "helix.pauseAria": "Pause or resume 3D code helix rotation",
      "helix.reset": "Reset",
      "helix.resetAria": "Reset 3D helix view",

      "ws.index": "02 / Workstation",
      "ws.title": "Real local workstation, bundled inside the wheel",
      "ws.intro":
        "Inspect module topology, audit explainable health deductions, or watch the unedited 72-second recording of RepoDNA v1.0.1 analyzing its own repository.",
      "ws.archLink": "Workstation architecture",
      "ws.tablistAria": "RepoDNA Workstation views",
      "ws.tabArch": "Architecture Studio",
      "ws.tabReport": "Health & Transparency Report",
      "ws.tabVideo": "72s Walkthrough (MP4)",
      "ws.zoom": "Inspect full size",
      "ws.archAlt":
        "RepoDNA v1.0.1 Architecture Studio analyzing its own repository with 85 package clusters, Tarjan SCC cycle highlighting, and module inspector.",
      "ws.archLbTitle": "Architecture Studio — Live Capture (1440×900)",
      "ws.archCaptionHtml":
        "<strong>Architecture Studio:</strong> 514 files, 94,651 LOC, 85 collapsed package clusters, and 2 detected circular dependency cycles.",
      "ws.reportAlt":
        "RepoDNA Explainable Rule-Based Architecture Health Report displaying AST coverage and exact deductions for cycles, coupling, complexity, hygiene, and secret safety.",
      "ws.reportLbTitle": "Health & Transparency Report — Live Capture (1440×900)",
      "ws.reportCaptionHtml":
        "<strong>Health &amp; Transparency Report:</strong> Deterministic deductions with AST coverage disclosure and file-level remediation evidence.",
      "ws.videoCaptionHtml":
        "<strong>Unedited 72-second capture:</strong> Launchpad scan, package clusters, code quality, agent context, guardian, and health report.",

      "wf.index": "03 / Workflows",
      "wf.title": "Three evidence-led workflows, zero target code execution",
      "wf.intro":
        "Static AST analysis is not compiler type-checking and static test mapping is not runtime coverage. Every output cites verifiable file evidence and discloses its boundaries.",
      "wf.01.title": "Explore repository architecture",
      "wf.01.desc":
        "Parse Python, TypeScript, JavaScript, Go, Rust, C#, Java, C, and C++ with Tree-sitter ASTs to inspect directed module dependencies, fan-in/fan-out, Git hotspots, and federated multi-repo workspaces.",
      "wf.02.title": "Find architectural and quality issues",
      "wf.02.descHtml":
        "Isolate Tarjan SCC circular dependencies, evaluate declarative layer contracts, surface complexity hotspots and Winnowing Type-1/Type-2 clones, mask secrets with <code>[REDACTED]</code>, and export validated SARIF 2.1.0.",
      "wf.03.title": "Prepare bounded context for AI coding agents",
      "wf.03.descHtml":
        "Expose 47 read-only MCP tools across four scoped profiles (<code>minimal</code>, <code>architecture</code>, <code>code-intelligence</code>, <code>full</code>) with token-budgeted context packs, exact vs. estimated tokenizer disclosure, and negative-task abstention.",

      "graph.index": "04 / Interactive Sample",
      "graph.title": "How RepoDNA inspects dependencies and cycles",
      "graph.introHtml":
        "Select any module in this synthetic educational graph to inspect outgoing imports, incoming dependents, and how a circular dependency (<code>ARCH-001</code>) is isolated.",
      "graph.svgAria": "Precomputed educational dependency graph sample",
      "graph.nodeAriaPrefix": "Inspect",
      "graph.disclaimer":
        "Synthetic educational sample (not live repository analysis or real codebase extract). Dashed edges illustrate an ARCH-001 strongly connected cycle.",
      "graph.inspKicker": "SYNTHETIC EDUCATIONAL INSPECTOR",
      "graph.inspOut": "OUTGOING IMPORTS",
      "graph.inspIn": "INCOMING DEPENDENTS",
      "graph.cyclePrefix": "ARCH-001 Cycle:",
      "graph.cycleSuffix": "Cutting the reverse edge breaks the strongly connected component.",

      "eco.index": "05 / Installation & Ecosystem",
      "eco.title": "Install via PyPI, VS Code Marketplace, or GitHub",
      "eco.introHtml":
        "Requires Python 3.12+. Python distribution <code>v1.0.2</code> (VS Code extension <code>v1.0.1</code>).",
      "eco.pypiTitleHtml": 'PyPI Package <span class="eco-badge">Python v1.0.2</span>',
      "eco.pypiDesc":
        "Self-contained wheel with the production React Workstation UI bundled inside.",
      "eco.pypiLink": "Open on PyPI",
      "eco.vscodeTitleHtml": 'VS Code Extension <span class="eco-badge">published v1.0.1</span>',
      "eco.vscodeDesc":
        "6 Activity Bar views, 12 commands, UTF-16 diagnostics, and Workspace Trust.",
      "eco.vscodeLink": "Open Marketplace",
      "eco.ghTitleHtml": 'GitHub Action &amp; Releases <span class="eco-badge">v1.0.2</span>',
      "eco.ghDesc":
        "Fork-safe Composite Action, SHA-256 checksums, and CycloneDX 1.5 SBOM.",
      "eco.ghLink": "View Release",
      "eco.noticeNamingHtml":
        "<strong>Package Naming Notice:</strong> The PyPI name <code>repodna</code> belongs to an unrelated third-party project. Always install <code>repodna-engine</code> — Python <code>import repodna</code>, the <code>repodna</code> CLI, and the <code>repodna-engine</code> alias for direct <code>uvx repodna-engine mcp</code> launches all work out of the box.",
      "eco.noticeRegistryHtml":
        "<strong>Registry Status:</strong> Open VSX and GitHub Actions Marketplace are currently <code>Not Published</code>. GHCR container publishing is <code>Release-Gated</code> behind <code>vars.ENABLE_GHCR_PUBLISH</code>; build locally from <code>docker/Dockerfile</code>.",

      "bench.index": "06 / Benchmark Evidence",
      "bench.title": "Reproducible measurements, honest scope",
      "bench.introHtml":
        "Every figure below comes directly from committed JSON artifacts in <code>benchmarks/results/</code>.",
      "bench.fig1": "Warm incremental run on RepoDNA (504 files, 93,316 LOC · 4.02× vs cold)",
      "bench.fig2": "Held-out File Recall@5 (12 pos) · 86.67% abstention (13/15 neg)",
      "bench.fig3Num": "60 min",
      "bench.fig3": "Live monitoring soak: 50/50 OK, 0 failures, +2.92 MB RSS, 0.37% CPU",
      "bench.fig4": "Median declarative plugin evaluation across 4 rule packs (388 files)",
      "bench.thArtifact": "Artifact",
      "bench.thResult": "Measured Result",
      "bench.thScope": "Scope & Caveat",
      "bench.r1Res": "504 files: 1,046 → 261 ms (58.9 MB RSS) · 5,050 files: 12,622 → 4,836 ms (120.2 MB RSS)",
      "bench.r1Scope": "Real RepoDNA repo + synthetic 1,050 & 5,050 file fixtures",
      "bench.r2Res": "91.67% Recall@5 · 86.67% abstention",
      "bench.r2ScopeHtml":
        "Local estimated tokenizer (<code>heuristic_code_v1</code>); no external LLM A/B study claimed",
      "bench.r3Res": "3,600.5 s · 60 edits · 1,204 SSE events · 0 failures",
      "bench.r3Scope": "Continuous local file-watch soak test on Windows 11 / Python 3.12",
      "bench.r4Res": "Pallets (2/2) · Encode (1/1) declared edges · 3,840 → 911 ms warm",
      "bench.r4Scope": "Small sample (3 Python package edges); does not imply general cross-ecosystem accuracy",

      "cta.title": "Inspect your architecture before the next change.",
      "cta.desc":
        "Install the local Python engine, explore the MIT-licensed source code on GitHub, or browse full English and Turkish documentation.",
      "cta.explore": "Explore Source",

      "footer.brandHtml":
        "<strong>RepoDNA v1.0.2</strong> · MIT License · Local-first, zero target code execution.",
      "footer.security": "Security",
      "footer.contributing": "Contributing",

      "lb.defaultTitle": "Screenshot Preview",
      "lb.close": "Close",
      "lb.closeAria": "Close screenshot preview",
    },

    tr: {
      "meta.title": "RepoDNA — Yerel Öncelikli Mimari ve Kod Analizi",
      "meta.description":
        "Kod tabanınızı değiştirmeden önce anlayın. Geliştiriciler ve yapay zekâ kodlama ajanları için açık kaynaklı, yerel öncelikli mimari grafikleri, kod kalitesi analizleri ve 47 salt okunur MCP aracı — hedef kod çalıştırmadan.",
      "a11y.primaryNav": "Ana gezinme",
      "a11y.mobileNav": "Mobil gezinme",
      "a11y.langSwitch": "Dil seçimi",
      "a11y.themeToggle": "Renk temasını değiştir",
      "a11y.menuToggle": "Gezinme menüsünü aç veya kapat",
      "a11y.langAnnounce": "Dil Türkçe olarak değiştirildi.",
      "nav.product": "Ürün",
      "nav.docs": "Dokümantasyon",
      "nav.github": "GitHub",
      "nav.install": "Kurulum",
      "nav.workflows": "İş Akışları",
      "nav.sampleGraph": "Örnek Grafik",
      "nav.benchmarks": "Performans Ölçümleri",
      "nav.docsEn": "Docs (EN)",
      "nav.docsTr": "Dokümantasyon (TR)",
      "theme.dark": "Koyu",
      "theme.light": "Açık",

      "hero.kicker": "Yerel öncelikli · Hedef kod çalıştırmadan · MIT",
      "hero.title": "Kod tabanınızı değiştirmeden önce anlayın.",
      "hero.lead":
        "Geliştiriciler ve yapay zekâ kodlama ajanları için statik mimari grafikleri, kod kalitesi analizleri ve 47 salt okunur MCP aracı — tamamen yerel ortamınızda.",
      "hero.installBtn": "repodna-engine Kur",
      "hero.docsLink": "Dokümantasyon",
      "hero.copy": "Kopyala",
      "hero.copied": "Kopyalandı",

      "helix.ariaLabel":
        "Monospace kaynak kod karakterlerinden oluşan etkileşimli, açıklayıcı 3B çift sarmal heykeli. Döndürmek için ok tuşlarını, duraklatmak veya sürdürmek için Boşluk tuşunu, görünümü sıfırlamak için R tuşunu kullanın.",
      "helix.caption": "Açıklayıcı 3B kod heykeli · Sürükleyin veya ok tuşlarını kullanın",
      "helix.pause": "Duraklat",
      "helix.resume": "Sürdür",
      "helix.pauseAria": "3B kod sarmalı dönüşünü duraklat veya sürdür",
      "helix.reset": "Sıfırla",
      "helix.resetAria": "3B sarmal görünümünü sıfırla",

      "ws.index": "02 / Çalışma Ortamı",
      "ws.title": "Python wheel paketiyle gelen gerçek yerel çalışma ortamı",
      "ws.intro":
        "Modül topolojisini inceleyin, açıklanabilir kod sağlığı kesintilerini denetleyin veya RepoDNA v1.0.1'in kendi kod deposunu yerel olarak analiz ettiği kesintisiz 72 saniyelik kaydı izleyin.",
      "ws.archLink": "Çalışma ortamı mimarisi",
      "ws.tablistAria": "RepoDNA Çalışma Ortamı görünümleri",
      "ws.tabArch": "Mimari Analiz Stüdyosu",
      "ws.tabReport": "Kod Sağlığı ve Şeffaflık Raporu",
      "ws.tabVideo": "72 sn Video Turu (MP4)",
      "ws.zoom": "Tam boyutta incele",
      "ws.archAlt":
        "RepoDNA v1.0.1 Mimari Analiz Stüdyosu'nun 85 paket kümesi, Tarjan SCC döngü vurgusu ve modül denetçisiyle kendi kod deposunu analiz eden ekran görüntüsü.",
      "ws.archLbTitle": "Mimari Analiz Stüdyosu — Canlı Kayıt (1440×900)",
      "ws.archCaptionHtml":
        "<strong>Mimari Analiz Stüdyosu:</strong> 514 dosya, 94.651 LOC, 85 daraltılmış paket kümesi ve tespit edilen 2 döngüsel bağımlılık.",
      "ws.reportAlt":
        "AST kapsamı ile döngüler, bağımlılık yoğunluğu, karmaşıklık, hijyen ve gizli bilgi güvenliği için kesin kesintileri gösteren RepoDNA Kod Sağlığı ve Şeffaflık Raporu.",
      "ws.reportLbTitle": "Kod Sağlığı ve Şeffaflık Raporu — Canlı Kayıt (1440×900)",
      "ws.reportCaptionHtml":
        "<strong>Kod Sağlığı ve Şeffaflık Raporu:</strong> AST kapsamı bildirimi ve dosya düzeyinde çözüm kanıtlarıyla deterministik kesintiler.",
      "ws.videoCaptionHtml":
        "<strong>Kesintisiz 72 saniyelik kayıt:</strong> Başlangıç taraması, paket kümeleri, kod kalitesi, ajan bağlamı, guardian ve kod sağlığı raporu.",

      "wf.index": "03 / İş Akışları",
      "wf.title": "Kanıta dayalı üç iş akışı, hedef kod çalıştırmadan",
      "wf.intro":
        "Statik AST analizi derleyici tip denetimi değildir; statik test eşlemesi de çalışma zamanı kapsamı değildir. Her çıktı doğrulanabilir dosya kanıtı sunar ve kapsam sınırlarını açıkça belirtir.",
      "wf.01.title": "Kod deposu mimarisini keşfedin",
      "wf.01.desc":
        "Yönlendirilmiş modül bağımlılıklarını, fan-in/fan-out değerlerini, Git sıcak noktalarını ve çoklu depo çalışma alanlarını incelemek için Python, TypeScript, JavaScript, Go, Rust, C#, Java, C ve C++ kodlarını Tree-sitter AST ile ayrıştırın.",
      "wf.02.title": "Mimari ve kod kalitesi sorunlarını tespit edin",
      "wf.02.descHtml":
        "Tarjan SCC döngüsel bağımlılıklarını izole edin, bildirimsel katman sözleşmelerini değerlendirin, karmaşıklık sıcak noktalarını ve Winnowing Type-1/Type-2 kopyalarını ortaya çıkarın, gizli bilgileri <code>[REDACTED]</code> ile maskeleyin ve doğrulanmış SARIF 2.1.0 çıktısı alın.",
      "wf.03.title": "Yapay zekâ kodlama ajanları için sınırlı bağlam hazırlayın",
      "wf.03.descHtml":
        "Dört kapsamlı profil (<code>minimal</code>, <code>architecture</code>, <code>code-intelligence</code>, <code>full</code>) üzerinden 47 salt okunur MCP aracı sunun; token bütçeli bağlam paketleri, kesin/tahmini tokenizer bildirimi ve kapsam dışı görevlerde çekimserlik sağlayın.",

      "graph.index": "04 / Etkileşimli Örnek",
      "graph.title": "RepoDNA bağımlılıkları ve döngüleri nasıl inceler",
      "graph.introHtml":
        "Giden içe aktarmaları, gelen bağımlıları ve bir döngüsel bağımlılığın (<code>ARCH-001</code>) nasıl izole edildiğini görmek için bu sentetik eğitim grafiğindeki herhangi bir modülü seçin.",
      "graph.svgAria": "Önceden hesaplanmış eğitim amaçlı bağımlılık grafiği örneği",
      "graph.nodeAriaPrefix": "İncele:",
      "graph.disclaimer":
        "Sentetik eğitim örneği (canlı kod deposu analizi veya gerçek kod tabanı çıktısı değildir). Kesikli kenarlar bir ARCH-001 güçlü bağlantılı döngüsünü gösterir.",
      "graph.inspKicker": "SENTETİK EĞİTİM DENETÇİSİ",
      "graph.inspOut": "GİDEN İÇE AKTARMALAR",
      "graph.inspIn": "GELEN BAĞIMLILAR",
      "graph.cyclePrefix": "ARCH-001 Döngüsü:",
      "graph.cycleSuffix": "Ters kenarı kesmek güçlü bağlantılı bileşeni (SCC) kırar.",

      "eco.index": "05 / Kurulum ve Ekosistem",
      "eco.title": "PyPI, VS Code Marketplace veya GitHub üzerinden kurun",
      "eco.introHtml":
        "Python 3.12+ gerektirir. Güncel Python paketi <code>v1.0.2</code> (VS Code eklentisi <code>v1.0.1</code>).",
      "eco.pypiTitleHtml": 'PyPI Paketi <span class="eco-badge">Python v1.0.2</span>',
      "eco.pypiDesc":
        "Derlenmiş React Workstation arayüzünü içinde barındıran bağımsız wheel paketi.",
      "eco.pypiLink": "PyPI'da Aç",
      "eco.vscodeTitleHtml": 'VS Code Eklentisi <span class="eco-badge">yayında v1.0.1</span>',
      "eco.vscodeDesc":
        "6 Activity Bar görünümü, 12 komut, UTF-16 tanılama ve Workspace Trust desteği.",
      "eco.vscodeLink": "Marketplace'te Aç",
      "eco.ghTitleHtml": 'GitHub Action ve Sürümler <span class="eco-badge">v1.0.2</span>',
      "eco.ghDesc":
        "Fork güvenli Composite Action, SHA-256 doğrulama özetleri ve CycloneDX 1.5 SBOM.",
      "eco.ghLink": "Sürümü Görüntüle",
      "eco.noticeNamingHtml":
        "<strong>Paket Adlandırma Notu:</strong> PyPI üzerindeki <code>repodna</code> adı ilgisiz bir üçüncü taraf projeye aittir. Her zaman <code>repodna-engine</code> paketini kurun — Python <code>import repodna</code>, <code>repodna</code> CLI komutu ve doğrudan <code>uvx repodna-engine mcp</code> başlatması için <code>repodna-engine</code> takma adı kutudan çıktığı gibi çalışır.",
      "eco.noticeRegistryHtml":
        "<strong>Kayıt Defteri Durumu:</strong> Open VSX ve GitHub Actions Marketplace şu anda <code>Yayınlanmadı</code> durumundadır. GHCR konteyner yayını <code>vars.ENABLE_GHCR_PUBLISH</code> arkasında <code>Sürüm Kapılı</code>dır; yerel olarak <code>docker/Dockerfile</code> dosyasından derleyebilirsiniz.",

      "bench.index": "06 / Performans Ölçümleri",
      "bench.title": "Tekrarlanabilir ölçümler, şeffaf kapsam",
      "bench.introHtml":
        "Aşağıdaki tüm değerler doğrudan <code>benchmarks/results/</code> altındaki ham JSON artefaktlarından alınmıştır.",
      "bench.fig1": "RepoDNA üzerinde sıcak artımlı çalışma (504 dosya, 93.316 LOC · soğuğa göre 4.02×)",
      "bench.fig2": "Held-out File Recall@5 (12 pozitif) · %86.67 çekimserlik (13/15 negatif)",
      "bench.fig3Num": "60 dk",
      "bench.fig3": "Canlı izleme kararlılık testi: 50/50 başarılı, 0 hata, +2.92 MB RSS, %0.37 CPU",
      "bench.fig4": "4 kural paketinde medyan bildirimsel eklenti değerlendirmesi (388 dosya)",
      "bench.thArtifact": "Artefakt",
      "bench.thResult": "Ölçülen Sonuç",
      "bench.thScope": "Kapsam ve Sınırlar",
      "bench.r1Res": "504 dosya: 1.046 → 261 ms (58.9 MB RSS) · 5.050 dosya: 12.622 → 4.836 ms (120.2 MB RSS)",
      "bench.r1Scope": "Gerçek RepoDNA kod deposu + sentetik 1.050 ve 5.050 dosyalı test setleri",
      "bench.r2Res": "%91.67 Recall@5 · %86.67 çekimserlik",
      "bench.r2ScopeHtml":
        "Yerel tahmini tokenizer (<code>heuristic_code_v1</code>); harici LLM A/B çalışması iddia edilmez",
      "bench.r3Res": "3.600,5 sn · 60 düzenleme · 1.204 SSE olayı · 0 hata",
      "bench.r3Scope": "Windows 11 / Python 3.12 üzerinde kesintisiz yerel dosya izleme testi",
      "bench.r4Res": "Pallets (2/2) · Encode (1/1) bildirilen kenarlar · 3.840 → 911 ms sıcak",
      "bench.r4Scope": "Küçük örneklem (3 Python paket kenarı); genel ekosistem doğruluğu iddia etmez",

      "cta.title": "Bir sonraki değişiklikten önce mimarinizi inceleyin.",
      "cta.desc":
        "Yerel Python motorunu kurun, GitHub'daki MIT lisanslı kaynak kodu inceleyin veya eksiksiz İngilizce ve Türkçe dokümantasyona göz atın.",
      "cta.explore": "Kaynak Kodu İncele",

      "footer.brandHtml":
        "<strong>RepoDNA v1.0.2</strong> · MIT Lisansı · Yerel öncelikli, hedef kod çalıştırmadan.",
      "footer.security": "Güvenlik",
      "footer.contributing": "Katkıda Bulunma",

      "lb.defaultTitle": "Ekran Görüntüsü Önizleme",
      "lb.close": "Kapat",
      "lb.closeAria": "Ekran görüntüsü önizlemesini kapat",
    },
  };

  const GRAPH_NODES = {
    en: {
      cli: {
        title: "cli/main.py",
        summary: "Entry point for repodna start, analyze, quality, doctor, and mcp commands.",
        out: ["core/analyzer.py"],
        in: ["(entry point)"],
        cycle: null,
      },
      analyzer: {
        title: "core/analyzer.py",
        summary: "Coordinates static Tree-sitter parsing, graph assembly, and rule evaluation without executing target code.",
        out: ["parsers/resolver.py", "rules/health.py"],
        in: ["cli/main.py", "parsers/resolver.py (cycle edge)", "agent/context.py"],
        cycle: "core/analyzer.py → rules/health.py → parsers/resolver.py → core/analyzer.py",
      },
      resolver: {
        title: "parsers/resolver.py",
        summary: "Resolves static import specifiers to repository module identities across 9 languages.",
        out: ["core/analyzer.py (cycle edge)"],
        in: ["core/analyzer.py", "rules/health.py"],
        cycle: "core/analyzer.py → rules/health.py → parsers/resolver.py → core/analyzer.py",
      },
      health: {
        title: "rules/health.py",
        summary: "Computes deterministic architecture health deductions (cycles, coupling, size, secret hygiene).",
        out: ["parsers/resolver.py"],
        in: ["core/analyzer.py"],
        cycle: "core/analyzer.py → rules/health.py → parsers/resolver.py → core/analyzer.py",
      },
      mcp: {
        title: "mcp/server.py",
        summary: "Serves 47 read-only MCP tools with scoped profiles (minimal, architecture, code-intelligence, full).",
        out: ["agent/context.py"],
        in: ["(MCP client stdio)"],
        cycle: null,
      },
      context: {
        title: "agent/context.py",
        summary: "Compiles token-budgeted context packs and abstains honestly on out-of-scope tasks.",
        out: ["core/analyzer.py"],
        in: ["mcp/server.py"],
        cycle: null,
      },
    },
    tr: {
      cli: {
        title: "cli/main.py",
        summary: "repodna start, analyze, quality, doctor ve mcp komutları için giriş noktası.",
        out: ["core/analyzer.py"],
        in: ["(giriş noktası)"],
        cycle: null,
      },
      analyzer: {
        title: "core/analyzer.py",
        summary: "Hedef kodu çalıştırmadan statik Tree-sitter ayrıştırmasını, bağımlılık grafiği oluşturmayı ve kural değerlendirmesini koordine eder.",
        out: ["parsers/resolver.py", "rules/health.py"],
        in: ["cli/main.py", "parsers/resolver.py (döngü kenarı)", "agent/context.py"],
        cycle: "core/analyzer.py → rules/health.py → parsers/resolver.py → core/analyzer.py",
      },
      resolver: {
        title: "parsers/resolver.py",
        summary: "9 dilde statik içe aktarma ifadelerini kod deposu modül kimliklerine çözümler.",
        out: ["core/analyzer.py (döngü kenarı)"],
        in: ["core/analyzer.py", "rules/health.py"],
        cycle: "core/analyzer.py → rules/health.py → parsers/resolver.py → core/analyzer.py",
      },
      health: {
        title: "rules/health.py",
        summary: "Deterministik mimari sağlık kesintilerini (döngüler, bağımlılık yoğunluğu, boyut, gizli bilgi hijyeni) hesaplar.",
        out: ["parsers/resolver.py"],
        in: ["core/analyzer.py"],
        cycle: "core/analyzer.py → rules/health.py → parsers/resolver.py → core/analyzer.py",
      },
      mcp: {
        title: "mcp/server.py",
        summary: "Kapsamlı profillerle (minimal, architecture, code-intelligence, full) 47 salt okunur MCP aracı sunar.",
        out: ["agent/context.py"],
        in: ["(MCP istemci stdio)"],
        cycle: null,
      },
      context: {
        title: "agent/context.py",
        summary: "Token bütçeli bağlam paketleri derler ve kapsam dışı görevlerde dürüstçe çekimser kalır.",
        out: ["core/analyzer.py"],
        in: ["mcp/server.py"],
        cycle: null,
      },
    },
  };

  function normalizeLang(raw) {
    if (!raw || typeof raw !== "string") return null;
    const base = raw.trim().toLowerCase().split(/[-_]/)[0];
    return SUPPORTED.has(base) ? base : null;
  }

  function getUrlLang() {
    try {
      const params = new URLSearchParams(window.location.search);
      return normalizeLang(params.get("lang"));
    } catch {
      return null;
    }
  }

  function getStoredLang() {
    try {
      return normalizeLang(localStorage.getItem(STORAGE_KEY));
    } catch {
      return null;
    }
  }

  function saveStoredLang(lang) {
    try {
      localStorage.setItem(STORAGE_KEY, lang);
    } catch {
      // Storage unavailable (private browsing / restricted iframe)
    }
  }

  function getBrowserLang() {
    try {
      const list = Array.isArray(navigator.languages) && navigator.languages.length
        ? navigator.languages
        : [navigator.language];
      for (const item of list) {
        const hit = normalizeLang(item);
        if (hit) return hit;
      }
    } catch {}
    return null;
  }

  function resolveInitialLang() {
    return getUrlLang() || getStoredLang() || getBrowserLang() || "en";
  }

  let currentLang = resolveInitialLang();
  const listeners = new Set();

  function t(key, lang = currentLang) {
    const table = DICT[lang] || DICT.en;
    return key in table ? table[key] : (DICT.en[key] ?? key);
  }

  function getGraphNodes(lang = currentLang) {
    return GRAPH_NODES[lang] || GRAPH_NODES.en;
  }

  function syncUrl(lang) {
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("lang", lang);
      window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    } catch {}
  }

  function applyDom(lang, { announce = false } = {}) {
    document.documentElement.lang = lang;
    document.documentElement.dataset.lang = lang;

    // Title & meta description
    document.title = t("meta.title", lang);
    const descMeta = document.querySelector('meta[name="description"]');
    if (descMeta) descMeta.setAttribute("content", t("meta.description", lang));

    // Plain text keys
    for (const el of document.querySelectorAll("[data-i18n]")) {
      const key = el.getAttribute("data-i18n");
      if (key) el.textContent = t(key, lang);
    }

    // Controlled rich HTML keys (for inline <strong> / <code> spans)
    for (const el of document.querySelectorAll("[data-i18n-html]")) {
      const key = el.getAttribute("data-i18n-html");
      if (key) el.innerHTML = t(key, lang);
    }

    // Attribute translations
    for (const el of document.querySelectorAll("[data-i18n-aria-label]")) {
      const key = el.getAttribute("data-i18n-aria-label");
      if (key) el.setAttribute("aria-label", t(key, lang));
    }
    for (const el of document.querySelectorAll("[data-i18n-alt]")) {
      const key = el.getAttribute("data-i18n-alt");
      if (key) el.setAttribute("alt", t(key, lang));
    }
    for (const el of document.querySelectorAll("[data-i18n-lightbox-title]")) {
      const key = el.getAttribute("data-i18n-lightbox-title");
      if (key) el.setAttribute("data-lightbox-title", t(key, lang));
    }

    // Localized docs href (points to TR docs in Turkish, EN docs in English)
    const docsHref =
      lang === "tr"
        ? "https://github.com/Cihanak1/RepoDNA/blob/main/docs/README.tr.md"
        : "https://github.com/Cihanak1/RepoDNA/blob/main/docs/README.md";
    for (const el of document.querySelectorAll("[data-i18n-docs-link]")) {
      el.setAttribute("href", docsHref);
    }

    // Graph node accessible names
    const prefix = t("graph.nodeAriaPrefix", lang);
    for (const node of document.querySelectorAll(".g-node[data-node-file]")) {
      const file = node.getAttribute("data-node-file");
      if (file) node.setAttribute("aria-label", `${prefix} ${file}`);
    }

    // Helix pause/resume labels (without touching geometry, atlas, or animation loop)
    const pauseBtn = document.getElementById("helix-pause-btn");
    if (pauseBtn) {
      pauseBtn.dataset.labelPause = t("helix.pause", lang);
      pauseBtn.dataset.labelResume = t("helix.resume", lang);
      pauseBtn.setAttribute("aria-label", t("helix.pauseAria", lang));
      if (window.__repodnaHelix && typeof window.__repodnaHelix.refreshLabels === "function") {
        window.__repodnaHelix.refreshLabels();
      } else {
        const lbl = pauseBtn.querySelector("[data-pause-label]");
        if (lbl) {
          const paused = pauseBtn.getAttribute("aria-pressed") === "true";
          lbl.textContent = paused ? t("helix.resume", lang) : t("helix.pause", lang);
        }
      }
    }

    // Update language switcher segmented control states
    for (const btn of document.querySelectorAll("[data-lang-btn]")) {
      const active = btn.getAttribute("data-lang-btn") === lang;
      btn.setAttribute("aria-pressed", String(active));
      btn.classList.toggle("is-active", active);
    }

    // Screen reader announcement
    if (announce) {
      const live = document.getElementById("i18n-live-status");
      if (live) {
        live.textContent = "";
        window.requestAnimationFrame(() => {
          live.textContent = t("a11y.langAnnounce", lang);
        });
      }
    }
  }

  function setLanguage(nextLang, { persist = true, updateUrl = true, announce = true } = {}) {
    const normalized = normalizeLang(nextLang) || "en";
    currentLang = normalized;
    if (persist) saveStoredLang(normalized);
    if (updateUrl) syncUrl(normalized);
    applyDom(normalized, { announce });
    for (const cb of listeners) {
      try { cb(normalized); } catch {}
    }
    return normalized;
  }

  function init() {
    // Bind segmented language switcher buttons
    const langBtns = Array.from(document.querySelectorAll("[data-lang-btn]"));
    langBtns.forEach((btn, idx) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-lang-btn");
        if (target && target !== currentLang) {
          setLanguage(target, { persist: true, updateUrl: true, announce: true });
        }
      });
      btn.addEventListener("keydown", (e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
          e.preventDefault();
          const next = langBtns[(idx + 1) % langBtns.length];
          if (next) {
            next.focus();
            const target = next.getAttribute("data-lang-btn");
            if (target && target !== currentLang) {
              setLanguage(target, { persist: true, updateUrl: true, announce: true });
            }
          }
        }
      });
    });

    // Cross-tab sync
    window.addEventListener("storage", (e) => {
      if (e.key === STORAGE_KEY) {
        const next = normalizeLang(e.newValue) || "en";
        if (next !== currentLang) {
          setLanguage(next, { persist: false, updateUrl: false, announce: false });
        }
      }
    });

    // Apply initial language synchronously without mutating URL if no ?lang= was passed
    const hasUrlParam = getUrlLang() !== null;
    if (hasUrlParam) saveStoredLang(currentLang);
    applyDom(currentLang, { announce: false });
  }

  window.RepoDNAI18n = {
    getLang: () => currentLang,
    t,
    getGraphNodes,
    setLanguage,
    onChange: (fn) => {
      listeners.add(fn);
      return () => listeners.delete(fn);
    },
    getDictionaryKeys: () => ({
      en: Object.keys(DICT.en),
      tr: Object.keys(DICT.tr),
    }),
    init,
  };
})();
