"""Staff wireframe additions. Called by generate.py; no live data or app actions."""
from html import escape


def generate_staff(out, rect, text, lines, control, field):
    screens = {
        'teacher-dashboard': ('Öğrenci paneli', 'UI-08 · Öğretmen', 'UC-09 · FR-07, FR-32, FR-34'),
        'admin-dashboard': ('Öğrenci paneli', 'UI-08 · Yönetici', 'UC-10 · FR-07, FR-33, FR-34'),
        'assignments': ('Atamalar ve hesaplar', 'UI-09 · Yönetici', 'UC-02 · FR-08, FR-09, FR-12'),
        'account': ('Hesabım', 'Tüm roller', 'UC-01 · FR-03, FR-04, FR-06'),
    }
    for key, (title, role, refs) in screens.items():
        for mode in ('desktop', 'phone'):
            phone = mode == 'phone'
            width = 360 if phone else 1440
            x, w = (20, 320) if phone else (290, 1090)
            y = 190 if phone else 150
            body = [text(x, y, title, 25 if phone else 34, weight=700),
                    text(x, y+32, role, 16, weight=600), text(x, y+57, refs, 12),
                    text(x, y+80, 'Örnek yerleşim · canlı veri içermez', 13)]
            y += 108

            def note(label, content, fill='#edf0f4'):
                nonlocal y
                import textwrap
                wrap = 34 if phone else 128
                count = len(textwrap.wrap(content, wrap))
                height = 56 + count*20
                body.extend([rect(x, y, w, height, fill), text(x+16, y+29, label, 15, weight=700),
                             lines(x+16, y+55, content, wrap, 13)])
                y += height+20

            def fields(items):
                nonlocal y
                col = w if phone else (w-20*(len(items)-1))/len(items)
                for i, (label, value) in enumerate(items):
                    body.append(field(x if phone else x+i*(col+20), y, col, label, value))
                    if phone:
                        y += 88
                if not phone:
                    y += 88

            def buttons(labels):
                nonlocal y
                for i, label in enumerate(labels):
                    body.append(control(x if phone else x+i*280, y, w if phone else 260, label, '#fff'))
                    if phone:
                        y += 56
                if not phone:
                    y += 64

            def heading(label):
                nonlocal y
                body.append(text(x, y+20, label, 18, weight=700))
                y += 40

            if key == 'account':
                note('Hesap bilgileri', 'Portal kimliği, ad soyad ve rol sunucudaki hesabından gelir. Bu alanlar salt okunurdur. Öğretmen hesabında branş da gösterilir.')
                fields([('Ad soyad', 'Örnek Öğrenci'), ('Portal kimliği', 'OGR-1001'), ('Rol', 'Öğrenci')])
                note('Oturumu kapat', 'Çıkış yapınca hesap verileri ekrandan temizlenir ve giriş sayfası açılır. Geri düğmesi korunan sayfaları yeniden açmaz.')
                buttons(['Çıkış yap'])
                note('Boş / hata durumları', 'Hesap yükleniyor: bekleme bildirimi. Bağlantı hatası: tekrar dene. Oturum sona erdi: girişe dön. Sunucu çıkışı başarısız: yerel veriler temizlenir; çıkışı tekrar dene.')
            elif key != 'assignments':
                teacher = key == 'teacher-dashboard'
                note('Görüntüleme kapsamı', 'Yalnızca sana atanmış öğrenciler ve Kimya dersi.' if teacher else 'Yalnızca sana atanmış öğrenciler. Tüm dersler veya seçilen ders.')
                fields([('Sınıf', 'Tüm sınıflar ▾')] if teacher else [('Ders', 'Tüm dersler ▾'), ('Sınıf', 'Tüm sınıflar ▾')])
                buttons(['Sonuçları göster'])
                heading('Konu bazında başarı')
                rows = [('Öğrenci S1 · 10-A', 'Kimya · Kimyasal bağlar', '%45'),
                        ('Öğrenci S2 · 10-A', 'Kimya · Atomlar' if teacher else 'Matematik · Denklemler', '%70')]
                if not phone:
                    body.extend([rect(x, y, w, 44, '#e8ebf0'), text(x+16, y+28, 'Öğrenci / sınıf', 14, weight=700),
                                 text(x+340, y+28, 'Ders / konu', 14, weight=700), text(x+760, y+28, 'Başarı', 14, weight=700)])
                    y += 44
                for name, topic, rate in rows:
                    height = 140 if phone else 76
                    body.extend([rect(x, y, w, height), text(x+16, y+28, name, 15, weight=600)])
                    if phone:
                        body.extend([text(x+16, y+54, topic, 14), text(x+16, y+79, f'Başarı: {rate}', 14),
                                     text(x+16, y+111, 'Öğrenci ayrıntısı →', 14, weight=600)])
                    else:
                        body.extend([text(x+340, y+28, topic, 14), text(x+760, y+28, rate, 14),
                                     text(x+16, y+55, 'Öğrenci ayrıntısı →', 13)])
                    y += height+12
                heading('AI token kullanımı')
                fields([('Başlangıç tarihi', '01.11.2026'), ('Bitiş tarihi', '29.11.2026')])
                buttons(['Kullanımı göster'])
                note('Dönem kapsamı', 'İki tarih de dahildir. Sınıf filtresi uygulanır. Token toplamı ders filtresinden bağımsızdır.')
                for name, total in [('Öğrenci S1', '1.200 token · 3 istek'), ('Öğrenci S2', '0 token · 0 istek')]:
                    body.extend([rect(x, y, w, 78), text(x+16, y+28, name, 15, weight=600), text(x+16, y+55, total, 14)])
                    y += 90
                note('Boş / hata durumları', 'Atanmış öğrenci yok: yöneticinle iletişime geç. Not yok: başarı verisi yok; %0 gösterme. Kullanım yok: 0 token. Yükleniyor: bekleme bildirimi. İstek başarısız: tekrar dene. Yetkisiz öğrenci: erişim reddedildi.')
                note('Öğrenci ayrıntısı', 'Listeden seçilen öğrencinin aynı yetki kapsamındaki konu başarıları gösterilir. Öğrenci listesine dön bağlantısı ve mevcut filtreler korunur.')
            else:
                note('Yönetici kapsamı', 'Yalnızca grubundaki öğretmen ve öğrenciler. Yönetici hesapları silinemez. Yeni hesaplar portaldan alınır; açık kayıt yok.')
                heading('Atama listesi')
                note('Örnek grup', 'Öğretmen T1 · Kimya: Öğrenci S1, S2. Öğretmensiz öğrenciler ayrı listelenir; her öğrenci için ilgili derste atama yapılır.', '#fff')
                heading('Öğrenci atamasını düzenle')
                fields([('Öğrenci', 'Öğrenci S1 ▾'), ('Ders / yeni öğretmen', 'Kimya / Öğretmen T2 ▾')])
                buttons(['Öğretmen atamasını kaydet'])
                fields([('Öğrencinin yeni yöneticisi', 'Yönetici seç ▾')])
                buttons(['Öğrenciyi yöneticiye taşı'])
                note('Atama sonucu', 'Kaydedildi: öğrenci yeni öğretmenin panelinde görünür. Grup dışındaki öğretmen: bu öğretmen senin grubunda değil. Hata durumunda seçimi koru; tekrar dene.')
                heading('Öğretmeni başka yöneticiye taşı')
                fields([('Öğretmen', 'Öğretmen T1 ▾'), ('Yeni yönetici', 'Yönetici seç ▾')])
                note('Öğrenciler otomatik taşınmaz', 'Öğretmenin öğrencileri mevcut yöneticide kalır. Öğrenciyi taşımak için öğrenci atamasını ayrıca değiştir.')
                buttons(['Öğretmeni taşı'])
                heading('Portaldan yeni hesapları al')
                note('Mevcut atamalar korunur', 'Yalnızca yeni hesaplar ve ilk atamaları eklenir. Bekliyor, çalışıyor, tamamlandı, yeni hesap yok ve başarısız durumlarını göster.')
                buttons(['Yeni hesapları içe aktar'])
                heading('Hesabı sil')
                fields([('Silinecek öğrenci / öğretmen', 'Öğrenci S1 ▾')])
                buttons(['Silme onayını aç'])
                note('Onay görünümü · Öğrenci S1', 'Hesap, yüklenen kaynaklar ve üretilen içerikler silinecek. Kullanıcı tekrar giriş yapamayacak. Bu işlem geri alınamaz. Öğretmen silinirse öğrencileri ilgili derste öğretmensiz kalır; yeniden ata.')
                buttons(['Vazgeç', 'Hesabı ve verileri sil'])
                note('İşlem / hata durumları', 'İşlem sürerken ikinci gönderimi engelle. Başarıyı bildir ve listeyi yenile. Silme başarısızsa başarılı gösterme; tekrar dene. Yetkin yoksa işlem yapılamaz.')
            height = y+58
            head = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
                    f'<title id="title">{escape(role)} — {mode} wireframe</title>',
                    '<desc id="desc">Proposed staff interface. Controls are drawings. All sample data is illustrative. This is not a working application.</desc>',
                    rect(0, 0, width, height, '#f5f6f8', 0), rect(0, 0, width, 80, '#fff', 0),
                    text(24, 48, 'Chiron', 26, weight=700), text(width-(110 if phone else 240), 46, 'TASLAK', 12)]
            nav = [('teacher-dashboard', 'Öğrenci paneli')] if key == 'teacher-dashboard' else [('admin-dashboard', 'Öğrenci paneli'), ('assignments', 'Atamalar ve hesaplar')]
            if key == 'account':
                nav = [('courses', 'Derslerim')]
            nav.append(('account', 'Hesabım'))
            role_label = 'ÖĞRENCİ' if key == 'account' else ('ÖĞRETMEN' if key == 'teacher-dashboard' else 'YÖNETİCİ')
            if phone:
                head.extend([rect(20, 96, 320, 46), text(34, 124, 'Menü · '+role_label, 14)])
            else:
                head.extend([rect(0, 80, 230, height-80, '#fff', 0), text(26, 130, role_label, 12)])
                for n, (dest, label) in enumerate(nav):
                    head.append(f'<a href="index.html#{dest}" target="_top">'+rect(16, 160+n*62, 198, 48, '#e8ebf0' if dest == key else '#fff')+text(30, 190+n*62, label, 15)+'</a>')
                head.append(text(30, 160+len(nav)*62+30, 'Çıkış yap', 15))
            footer = [text(x, height-24, 'WBS-11.3 · Faruk Özbek · 02.12.2026 · Taslak', 11), '</svg>']
            (out/f'{key}-{mode}.svg').write_text(''.join(head+body+footer), encoding='utf-8')
    return {key: {'title': title, 'refs': refs, 'report_label': role} for key, (title, role, refs) in screens.items()}
