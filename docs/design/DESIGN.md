# DESIGN.md — Chiron Design System

> **Product:** Chiron — AI-Powered Study Assistant for Turkish K-12 Portals (Web + Capacitor Android/iOS)  
> **Design Lineage:** `claude/DESIGN.md` (Warm Editorial Academic Atmosphere) + `notion/DESIGN.md` (Structured Workspace & Analytics Density)  
> **Target Audience:** Turkish high-school students (10th grade+), teachers, and school administrators  
> **Compliance:** WCAG 2.1 AA (`NFR-15`), Responsive from `360px` (`NFR-13`), Turkish UI (`NFR-11`, all copy in `frontend/src/i18n/tr.ts`), Tailwind CSS (`frontend/AGENTS.md`)

---

## 1. Visual Theme & Atmosphere

Chiron feels like a **calm, sunlit academic study desk** — never a cold developer console and never a childish game.

- **Warm & Distraction-Free:** Students spend hours reading Turkish course notes, physics/chemistry formulas, and AI explanations. A warm parchment canvas (`#FAF8F5`) paired with crisp white elevated cards (`#FFFFFF`) and soft warm-stone secondary surfaces (`#F3EFE8`) reduces eye strain while maintaining razor-sharp legibility.
- **Editorial Authority Meets Structured Utility:** Content-heavy reading surfaces (AI answers, citations, study plans) follow Claude's generous spacing and calm typographic rhythm. Data-dense surfaces (3-pane Q&A workspace, curriculum trees, teacher/admin tables, AI Token Analytics) follow Notion's crisp alignment, compact filter bars, and predictable visual hierarchy.
- **One Unified Surface Language:** Every panel across every role uses the **same** rounded, softly bordered card grammar (`12px` radius, `1px solid #E6E1D8`). **Never** mix rounded bordered cards with bare heavy black top-ruled editorial blocks.

---

## 2. Color Palette & Semantic Tokens

Define all tokens in `frontend/src/index.css` under `@layer base` as CSS custom properties and map them to Tailwind utilities.

### 2.1 Surfaces & Neutrals
| Token | Hex | Role | Usage |
|---|---|---|---|
| `--bg-canvas` | `#FAF8F5` | Warm Parchment Canvas | Main application page background |
| `--bg-surface` | `#FFFFFF` | Pure White Surface | Primary cards, forms, chat bubbles, modals, tables |
| `--bg-subtle` | `#F3EFE8` | Warm Stone Subtle | Secondary panels (source sidebar, citation drawer, upload dropzone, table headers, subtle pills). *Replaces cold lavender `#E8ECFE`.* |
| `--bg-hover` | `#ECE6DC` | Warm Stone Hover | Hover state on list items, sidebar rows, ghost buttons |
| `--bg-navy` | `#1F2430` | Deep Warm Charcoal-Navy | Weekly plan summary hero banner, high-contrast dark badges |
| `--border-default` | `#E6E1D8` | Warm Hairline Border | All card borders, dividers, input borders (`1px solid`) |
| `--border-strong` | `#CFC7BA` | Strong Warm Border | Input hover, focused card outlines, dropzone dashed border |

### 2.2 Typography & Ink
| Token | Hex | Role | Contrast on `#FFFFFF` / `#FAF8F5` |
|---|---|---|---|
| `--ink-primary` | `#1F2430` | Primary Ink | `14.8:1` / `14.1:1` — Headings, primary body text |
| `--ink-secondary` | `#4A5162` | Secondary Ink | `7.9:1` / `7.5:1` — Subtitles, metadata, table labels |
| `--ink-muted` | `#6B7280` | Muted Ink | `4.8:1` / `4.6:1` — Helper hints, timestamps, placeholders (AA compliant) |
| `--ink-on-dark` | `#FAF8F5` | Inverse Ink | Text on `--bg-navy`. Primary brand buttons use `#FFFFFF` (`4.66:1`). |

### 2.3 Brand & Academic Accents
| Token | Hex | Role | Usage |
|---|---|---|---|
| `--brand-primary` | `#C94A32` | Terracotta Primary | Chiron logo, active nav underline, primary CTAs ("Gönder", "Özet oluştur", "Sınav oluştur"), active focus ring |
| `--brand-primary-hover` | `#B03E28` | Terracotta Hover | Hover state for primary CTA buttons |
| `--brand-soft` | `#FBECE8` | Soft Terracotta Tint | Active sidebar pill background, teacher note highlight, citation `[1]` active tint |
| `--academic-blue` | `#2D42B8` | Academic Cobalt | Unit numbers (`01`, `02`), inline clickable links, citation `[1]` default pill text, secondary info accents |
| `--academic-blue-soft` | `#EDF0FC` | Soft Cobalt Tint | Course badges (`Kimya 10`), inline `[1]` citation badge background, count pills (`2 / 20`) |

### 2.4 Semantic Status Colors (Always Pair Color With Text/Icon — `NFR-15`)
| State | Text / Icon | Surface Tint | Border | Turkish Label Examples |
|---|---|---|---|---|
| **Success** | `#166534` | `#EAF7EE` | `#BBE4C8` | `Hazır`, `Tamamlandı`, `Yükseliş ↑` |
| **Warning** | `#9A5B00` | `#FEF6E4` | `#F4D99E` | `İşleniyor`, `Kota %80+`, `Orta Zorluk` |
| **Danger** | `#B42318` | `#FDECEC` | `#F5C2BE` | `Başarısız`, `Zayıf (<%60)`, `Sil`, `Düşüş ↓` |
| **Neutral / Info** | `#374151` | `#F3EFE8` | `#E6E1D8` | `Bekliyor`, `Ertelendi`, `Sabit →` |

### 2.5 Pastel Course Card Accents (`Derslerim` Only)
- **Fizik:** `#F6DEC9` (Warm Peach)
- **Kimya:** `#E5E8FA` (Soft Periwinkle)
- **Matematik:** `#DDECE2` (Soft Sage)
- Always keep geometric SVG line-art at `opacity: 0.28` anchored strictly in the **bottom-right corner** with `pointer-events-none` and safe padding so it **never** overlaps course title text.

---

## 3. Typography & Math Rendering

- **No External Font Requests (`frontend-foundation.md`):** Use a refined, zero-latency system font stack with full Turkish diacritic support (`ç, ğ, ı, İ, ö, ş, ü`).
  - `--font-sans`: `ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif`
  - `--font-mono`: `ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace` (for activation codes `XXXX-XXXX`, token counts, portal IDs)
- **Tabular Numerals:** Apply `font-variant-numeric: tabular-nums` to all grades (`%45`), hours (`2 saat`), token counts (`142.500`), dates, and table columns.

| Level | Size / Line-Height | Weight | Tracking | Usage |
|---|---|---|---|---|
| **Page H1** | `28px–32px` / `1.2` | `700` | `-0.02em` | One primary `<h1>` per page (focus target on route change) |
| **Section H2** | `20px` / `1.3` | `650` | `-0.01em` | Card titles, panel headings |
| **Card H3** | `16px` / `1.35` | `600` | `0` | Topic cards, conversation titles, quiz questions |
| **Body** | `15px–16px` / `1.6` | `400` | `0` | AI answers, descriptions, passages |
| **Label / UI** | `13px–14px` / `1.4` | `500` | `0` | Form labels, nav items, buttons, badges |
| **Caption** | `12px` / `1.4` | `500` | `0.01em` | Timestamps, helper hints, chart axis labels |

### Markdown & KaTeX Math Rendering (Mandatory on `UI-04`, `UI-06`)
- Render all AI answers and quiz questions with `react-markdown` + `remark-gfm` + `remark-math` + `rehype-katex` (`katex/dist/katex.min.css`).
- **Inline math** (`$W = F_{\text{net}} \cdot \Delta x$`): inherits `--ink-primary`, subtle horizontal padding (`2px`).
- **Display math** (`$$...$$`): centered inside a scrollable `--bg-subtle` (`#F3EFE8`) container with `8px` radius and `12px 16px` padding so wide equations never overflow `360px` mobile screens.
- **Prose spacing:** Paragraphs `12px` bottom margin, bulleted lists `8px` item gap, Markdown tables styled with `1px solid #E6E1D8` and `--bg-subtle` header row.

---

## 4. Layout, Spacing & Elevation

- **Spacing Scale:** Strict `4px` base (`4, 8, 12, 16, 20, 24, 32, 40, 48px`).
- **Page Container:** Consistent `max-w-[1200px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8` across **all** pages including `Hesabım` (except `UI-04 Soru sor`, which uses a full-height workspace shell `max-w-[1440px]`).
- **Elevation (Whisper-Quiet Depth):**
  - Default card: `background: #FFFFFF; border: 1px solid #E6E1D8; border-radius: 12px; box-shadow: 0 1px 2px rgba(31, 36, 48, 0.04);`
  - Hover / interactive card: `border-color: #CFC7BA; box-shadow: 0 4px 12px rgba(31, 36, 48, 0.06);`
  - Drawer / Modal / Bottom-Sheet: `box-shadow: 0 12px 32px rgba(31, 36, 48, 0.12);`
- **Reduced Motion (`NFR-15`):** Wrap all transitions (`150ms ease`) in `@media (prefers-reduced-motion: no-preference)`.

---

## 5. Core Component Specifications

### 5.1 Navigation Shell (`<header>` — Semantic Fix)
- Use semantic `<header>` (never `<aside>`) for the sticky top bar (`height: 60px`, `background: #FFFFFF`, `border-bottom: 1px solid #E6E1D8`).
- Left: Chiron terracotta arc logo + bold `Chiron` wordmark.
- Center: Role-scoped navigation links (`Derslerim`, `Kaynaklarım`, `Soru sor`, `Özetlerim`, `Kısa sınavlar`, `Çalışma planım` for Student; `Öğrenci Performansı`, `AI Token Analitiği`, `Materyal & Quiz` for Teacher; `Öğrenci Performansı`, `AI Token Analitiği`, `Hesaplar & Atamalar` for Admin).
- Active link: `--ink-primary`, `font-weight: 600`, `2px solid #C94A32` bottom indicator.
- Right: `Hesabım` button showing user initials avatar pill + name/role.
- Mobile (`< 768px`): Compact header with logo + accessible menu button (`aria-expanded`, `44×44px` touch target) opening a clean vertical drawer.

### 5.2 Buttons & Touch Targets
- Minimum height `40px` on desktop, **`44px`** on touch/mobile (`NFR-13`, `NFR-15`).
- **Primary Button:** `bg-[#C94A32] hover:bg-[#B03E28] text-[#FFFFFF] rounded-[10px] font-medium px-4`. Disabled: `bg-[#E6E1D8] text-[#6B7280] cursor-not-allowed`.
- **Secondary Button:** `bg-[#FFFFFF] border border-[#E6E1D8] hover:bg-[#F3EFE8] text-[#1F2430] rounded-[10px]`.
- **Ghost / Subtle Button:** `bg-transparent hover:bg-[#F3EFE8] text-[#4A5162] rounded-[8px]`.
- **Danger Button:** `bg-[#FDECEC] hover:bg-[#FAD6D6] text-[#B42318] border border-[#F5C2BE] rounded-[10px]`.
- **Visible Focus Ring (All interactive elements):** `focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#C94A32]`.

### 5.3 Course Dropdowns & File Display
- **Standardized Course Label:** Always format consistently across every page as `"{CourseName} · {ClassName}"` (e.g., `Fizik 10 · 10-A`).
- **Clean Filename Truncation:** Strip or visually truncate noisy upload timestamps (`fizik-dersi-10sinif-..._20261012.pdf` → single-line `truncate` with full filename in `title` tooltip + compact badge for file type `PDF` / `DOCX` / `PPTX` and size `27,3 MB`).

### 5.4 Dashed Upload Dropzone (`UI-03` & Teacher Upload)
- Styled as a genuine interactive dropzone: `border: 2px dashed #CFC7BA; background: #F3EFE8; border-radius: 12px; padding: 24px;`.
- Drag-over state: `border-color: #C94A32; background: #FBECE8;`.
- Contains: upload icon, clear primary `"Dosya seç veya buraya sürükle"` button, accepted format & size hint (`PDF, DOCX, PPTX · En fazla 32 MB`), and explicit `"Yükle"` action.

### 5.5 Inline Citations `[1]` & Right Citation Drawer (`UI-04`, `UI-06`)
- Every `[1]`, `[2]` marker inside AI answers is an interactive `<button>` styled as a crisp cobalt pill (`bg-[#EDF0FC] text-[#2D42B8] hover:bg-[#2D42B8] hover:text-white rounded-full px-1.5 py-0.5 text-xs font-semibold`).
- Clicking `[1]` opens the **Citation Drawer** (right panel `340px` on desktop; bottom-sheet on mobile) displaying:
  - Source title + page/slide/heading badge (`Sayfa 2`),
  - Cleanly formatted excerpt quote inside a `--bg-subtle` block with terracotta left accent bar (`border-l-3 border-[#C94A32]`),
  - `"PDF sayfasını aç ↗"` secondary button, only for the student's own sources.
- Do **not** put `role="status"` on static expanded passages.

### 5.6 Empty States (Every Screen)
- Never render bare `"Henüz kayıt yok."` text.
- Every empty state sits inside a centered `--bg-surface` card with:
  1. Soft `--bg-subtle` circular icon container (`48×48px`),
  2. Clear `16px` bold title (`"Bu derste henüz hazır kaynak yok"`),
  3. 1-line helpful Turkish explanation,
  4. Direct primary or secondary CTA button (`"Kaynak yükle"` → `/ogrenci/kaynaklar?course=...`).

### 5.7 Data Visualization Palette (`Recharts` — `UI-10` & `UI-08`)
- Series colors (colorblind-friendly, warm-compatible):
  1. `#C94A32` (Terracotta — primary series / Kimya)
  2. `#2D42B8` (Academic Cobalt — Matematik / secondary)
  3. `#1F7A5C` (Emerald — Fizik / positive)
  4. `#D9822B` (Warm Amber — Çalışma Planı / warning)
  5. `#6B7280` (Slate — Global Average dashed reference line)
- Every chart MUST include a keyboard-accessible summary or toggleable data table (`"Tablo görünümü"`) to satisfy WCAG 2.1 AA (`NFR-15`).

---

## 6. Page-by-Page Blueprints (`UI-01` – `UI-10`)

### `UI-01` — Login, Account Activation & Password Reset (`/giris`, `/hesap-etkinlestir`, `/sifre-sifirla`)
- Split 2-column centered card (`max-w-[920px]`): left deep warm navy (`#1F2430`) brand panel with Chiron value propositions; right crisp white form card.
- **Activation form:** `Portal kimliği`, **`Aktivasyon kodu` (`XXXX-XXXX`, monospace uppercase input)**, `Yeni şifre` (8–128 chars), `Şifre tekrarı`.
- **Login form:** `Portal kimliği`, `Şifre`, `"Giriş yap"`, plus links: `"İlk kez mi geliyorsun? Hesabını etkinleştir"` and `"Şifreni mi unuttun? Kod ile sıfırla"`.
- Unified generic error banner (`FR-05`, red tint + icon).

### `UI-02` — Courses (`Derslerim`)
- Top 3-column pastel course cards (`Fizik 10`, `Kimya 10`, `Matematik 10`).
  - Active card: `2px solid #1F2430` outline + dark `✓` badge.
  - Inactive cards: subtle `1px solid rgba(31,36,48,0.08)` border + clean radio-style circle (replace misleading `↗` icon).
  - Fix `Matematik 10` SVG position so zero overlap occurs with `"Matematik 10"`.
- Below: 2-column unified white cards (`Üniteler ve konular` with cobalt `01, 02` numbers on left; `Ders kaynakları` with `2 / 20` badge, clean filenames, and `"Kaynakları yönet"` button on right).

### `UI-03` — Sources (`Kaynaklarım`)
- Course selector (`Fizik 10 · 10-A`) + two clean tabs inside the main card: **`Kendi Kaynaklarım (2/20)`** and **`Öğretmen Kaynakları (N)`** (read-only badge, usable in Q&A, no `İndir` or `Sil`).
- Top of `Kendi Kaynaklarım`: dashed drag-and-drop upload zone + live job status pills (`İşleniyor` amber spinner, `Hazır` green check, `Başarısız` red alert with error reason).
- File rows: truncated filename + format/size metadata. Only rows in `Kendi Kaynaklarım` have `İndir` and `Sil` (with confirmation modal).

### `UI-04` — Ask Questions (`Soru sor`) — Flagship 3-Pane NotebookLM Workspace
- **Desktop (`≥1024px`) Full-Height 3-Pane Layout:**
  1. **Left Rail (`280px`, `--bg-subtle`):**
     - Course selector at top + full-width terracotta **`+ Yeni Sohbet`** button.
     - Compact segmented toggle: **`Kaynaklar`** (Teacher Sources + My Sources, ready sources pre-selected by default, `"Tümünü seç"` toggle, bottom `"+ Kaynak Yükle"` button) | **`Sohbetler`** (chronological thread list with inline rename/delete).
  2. **Center Chat Stream (`flex-1`, `--bg-canvas`):**
     - Empty chat state: welcoming prompt + **3 course-specific clickable starter questions** (e.g., Physics questions for `Fizik 10`, Chemistry for `Kimya 10`).
     - Chronological messages (oldest → newest): user bubble right-aligned in `--bg-subtle`; Chiron answer left-aligned in `--bg-surface` card with **Markdown + KaTeX**, clickable inline **`[1]`** pills, timestamp, selected-source chips, and footer quick-actions (**`Kopyala`**, **`Özet oluştur`**, **`Quiz oluştur`**).
     - Sticky bottom **Composer Card**: auto-growing textarea (`Enter` sends, `Shift+Enter` newline), top micro-bar showing `"2 kaynak seçili"` + subtle **`Aylık AI kotası: %12`** progress bar, and terracotta `"Gönder"` button.
  3. **Right Citation Drawer (`340px`, collapsible on `[1]` click):** Displays passage quote, source name, page/slide/heading, and `"PDF sayfasını aç ↗"` (own sources only).
- **Mobile (`360px+`):** Center chat fills viewport; top bar has `"Kaynaklar (2)"` and `"Sohbetler"` buttons opening bottom-sheets; clicking `[1]` opens citation bottom-sheet.

### `UI-05` — Summaries (`Özetlerim`)
- 2-column layout (`5fr / 7fr`) using **unified white cards**:
  - **Left Card ("Yeni özet oluştur"):**
    1. Course selector + ready source checkboxes,
    2. **Topic selector (`topic_ids`)** multi-select chips from course curriculum,
    3. **3 Visual Style Cards:** `Hızlı Tekrar` (1–2 sayfa, formül odaklı), `Detaylı Özet` (varsayılan), `Sınav Hazırlık` (karşılaştırma & sık hatalar),
    4. **Custom Prompt textarea** with live character counter (`0 / 800`),
    5. Full-width terracotta `"Özet oluştur"` button.
  - **Right Card ("Özet arşivi"):** Two tabs/sections — **`Kendi Özetlerim`** and **`Öğretmenimin Paylaştıkları`** — showing job status (`Bekliyor / Hazırlanıyor / Hazır / Başarısız + Tekrar Dene`), style badge, date, and `"PDF İndir"` / `"Aç"` buttons. Rich empty state when empty.

### `UI-06` — Quizzes (`Kısa sınavlar`)
- Top segmented tabs: **`Öğretmenimin Atadığı Sınavlar`** (with pending count badge & `Son teslim` date pill) and **`Kendi Pratik Sınavlarım`**.
- **Self-study creation card:** Course selector, source checkboxes, optional topic focus, default `Karma Zorluk` indicator (`Kolay / Orta / Zor`), `"Sınav oluştur"` button.
- **Quiz-taking view:** Focused single-column reading card (`max-w-[760px]`), progress indicator (`Soru 3 / 8`), radio-group options (`44px` height, never color-only), KaTeX math support.
- **Post-submit results view:** Score banner, per-topic breakdown, each question marked with green/red icon + text (`Doğru` / `Yanlış`), Bloom difficulty tag, and clickable `[1]` citation opening the passage drawer.

### `UI-07` — Weekly Study Plan (`Çalışma planım`)
- **Top Dark Navy Week Banner (`#1F2430`):**
  - Left: Week switcher (`‹ Önceki Hafta` · `14–20 Aralık 2026` · `Bu Hafta`), grade sync date, and mode pill (`Odak Planı` or `Pekiştirme Modu`).
  - Right: Weekly adherence progress bar (`%60 tamamlandı · 3 konu · 4 / 10 saat`) + compact `"Haftalık hedef: 10 saat"` preference button.
- **Teacher Note Callout (if present):** Warm terracotta-tinted card (`#FBECE8`, left border `#C94A32`) showing the teacher's name, subject, and personal guidance note.
- **Focus Topics Grid:** Responsive 2-column (or 1-column if 1 item; balanced layout so 3 items span cleanly or pair with a weekly summary card). Each unified white card shows:
  - **Course badge** (`Kimya 10`, `--academic-blue-soft`), Topic title, and `2 saat` pill,
  - Reason + trend (`Başarın %45 ↓ · %60 hedefinin altında`),
  - **Interactive step checklist** with `44px`-accessible checkboxes (`completed_at`) + direct quick links (`Özet oluştur`, `Kısa sınav çöz`, `Soru sor`).
- **Deferred Backlog Accordion ("Sonraki Haftaya Kalanlar"):** Collapsed/secondary muted section listing weak topics deferred due to the weekly hour cap.
- **Past Weeks History Drawer/Tab:** Compact list of prior weeks with their completion percentages.

### `UI-08` — Teacher & Admin Student Performance Dashboard
- **Filter Bar:** Subject (fixed for Teacher, selectable for Admin), Class (`10-A`, `10-B`), Student search.
- **3-Tier Clarity:** Student table cleanly separates **Resmi Portal Başarısı** (with **`↑ / ↓ / →` trend arrows** and weak-topic text badges) and **Atanan Quiz Başarısı** (separate column/tab).
- **Teacher Active Mentor Toolbar & Row Actions:**
  - `"Kaynak Yükle & Paylaş"`, `"Quiz / Özet Oluştur ve Ata"` (opens AI generation → **Preview modal** where teacher sees `Kolay / Orta / Zor` tags, can remove individual questions or regenerate the whole quiz, set optional `due_at`, and target whole class or selected weak students — e.g., *"Bu konuda zayıf 7 öğrenciye ata"*!),
  - Per-student row actions: `"Çalışma Planına Not Ekle"` (scoped to teacher's subject) and `"Aktivasyon / Şifre Kodu Üret"`.
  - Bulk button: `"Sınıf İçin Toplu Kod Üret"` (printable/copyable modal).
- *(Old inline token block is completely removed from `UI-08` and moved to `UI-10`.)*

### `UI-09` — Admin Assignments & Accounts (`/yonetici/hesaplar`)
- Top action bar: `"Portaldan Yeni Hesapları İçe Aktar"` (with job status pill) + **`"Toplu Aktivasyon Kodu Üret"`** (printable/copyable modal).
- Tabbed table (`Öğrenciler` / `Öğretmenler`): inline teacher/admin assignment dropdowns, activation status badge (`Aktif` / `Bekliyor`), single-click **`"Kod Üret"`** (activation or password reset), and `"Hesabı Sil"` (confirmation dialog).

### `UI-10` — AI Token Analytics Dashboard (`/ogretmen/token-analitigi`, `/yonetici/token-analitigi`)
- **Multi-Dimensional Filter Bar:** Date presets (`Bugün`, `Son 7 Gün`, `Son 30 Gün`, `Bu Ay`) + custom date range picker, Class, Course (fixed to own subject for Teacher), Student search, Purpose (`Soru-Cevap`, `Özet`, `Quiz`, `Çalışma Planı`), and Role (`Öğrenci / Öğretmen` — Admin only).
- **KPI Strip (4 Equal Cards):**
  1. Toplam Token (selected range),
  2. Öğrenci Başına Ortalama (with comparison delta vs **Sınıf Ort.** and anonymous **Okul/Global Ort.** when `≥15` students),
  3. Kota Uyarısı (`≥%80` monthly limit count),
  4. Aktif Kullanıcı Sayısı.
- **Visualizations Grid (2×2 on desktop, stacked on mobile):**
  1. **Günlük Token Trendi** (stacked bar/area chart by course or purpose),
  2. **Ders & Sınıf Ortalama Kıyaslaması** (bar chart + dashed Global Average line when `≥15` students),
  3. **Kullanım Amacı Dağılımı** (horizontal bar/donut),
  4. **Öğrenci Detay Tablosu + `CSV İndir`:** Sortable columns — Student, Course breakdown, Monthly Quota progress bar (color + percentage text; Teachers see own subject breakdown + overall monthly quota % without other subjects' details), Class avg delta.

---

## 7. Responsive & Mobile (Capacitor Android/iOS) Rules

- **Minimum Viewport:** `360px` (`NFR-13`), zero horizontal page overflow.
- **Safe Areas:** Respect `env(safe-area-inset-top)` and `env(safe-area-inset-bottom)` for iOS notch and Android gesture bar.
- **Bottom Sheets:** Secondary panels (Q&A sources, Q&A threads, citation passage viewer, filter drawers) convert to bottom-sheets on `< 768px` with clear `Kapat` button and Escape / Android hardware back-button support (`FR-41`).
- **Native File & PDF Flows (`FR-39`):** File picker buttons and PDF open/download buttons use large `44px+` touch targets and clear loading spinners during native share/open handoffs.

---

## 8. Agent Do's & Don'ts (Guardrails for Coding Agents)

### DO
- Keep **all** Turkish UI strings in `frontend/src/i18n/tr.ts`; never hardcode Turkish labels in `.tsx` files.
- Use Tailwind layout utilities + shared component classes in `@layer components` of `frontend/src/index.css`.
- Render every AI answer and quiz stem through the shared Markdown + KaTeX component.
- Pair every status color with explicit text and/or an icon (`aria-hidden="true"` on decorative icons).
- Use unified `12px` rounded white cards with `1px solid #E6E1D8` borders across every page.
- Provide a clear action button inside every empty state.

### DON'T
- **Never** use heavy black top rules (`border-top: 2px solid #000`) to separate sections.
- **Never** use cold lavender (`#E8ECFE`) panels alongside warm parchment (`#FAF8F5`) — use Warm Stone (`#F3EFE8`).
- **Never** use `<aside>` for the top horizontal navigation bar — use `<header>` + `<nav>`.
- **Never** leave raw LaTeX strings (`$...$`) unrendered in the UI.
- **Never** expose raw timestamped filenames without truncation, or mismatch course dropdown formats across pages.
- **Never** rely on client-side route hiding as authorization (`NFR-03`); always handle `403`/`404`/`429` `application/problem+json` errors gracefully in Turkish.
