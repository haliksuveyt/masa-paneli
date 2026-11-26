# Masa Paneli

![Masa Paneli: masadaki telefonda canlı PC durumu, saat ve müzik](docs/kapak.jpg)

PC başındayken telefonunu (her gün kullandığın telefon da olur, çekmecedeki eski telefon da) Windows PC'nin yanında canlı durum + kontrol ekranına çevirir: saat, CPU/RAM/GPU/ağ, çalan şarkı ve medya tuşları, süreçler, kısayollar. Uygulama kurmak yok: PC'de tek Python dosyası (yalnız standart kütüphane) + küçük bir PowerShell yardımcısı, telefonda tarayıcı (Chrome'da "Uygulamayı yükle" ile tam ekran).

İki sayfa, yana kaydırarak (ya da alttaki noktalarla) geçilir:

| Sayfa | İçerik |
|---|---|
| **Canlı** | Saat (saniyeli), tarih, pil, açık kalma süresi · CPU, RAM, GPU (yük/°C/VRAM/W/MHz), ağ ↓↑ — her biri 2 dk'lık grafikle · Çalan medya: kapak, ilerleme çubuğu (dokununca o yere atlar), önceki/oynat/sonraki, ses kaydırıcısı + sustur |
| **Sistem** | En çok CPU / RAM yiyen süreçler (aynı adlılar toplanır) · Claude Code: aktif oturum + CLI süreç sayısı, son oturumlar (çalışıyor / az önce / ne zaman) · Diskler · Kısayollar · Kilitle, Ekranı kapat (basılı tut), Gece modu, Tam ekran |

Dikey ve yatayda ikisi de ekrana kaydırmasız sığar.

**OLED koruması** (telefon saatlerce açık kalırsa): saf siyah zemin; arayüz 90 sn'de bir birkaç piksel kayar (iz kalmasın); gece modu 23:00–07:00 arası ekranı karartır (düğmeyle oto / açık / kapalı).

**Yapmaz:** Claude kimlik dosyalarını okumaz, oturum dosyalarının içeriğini okumaz (yalnız ad + zaman), izin istemlerine uzaktan cevap vermez, rastgele komut çalıştırmaz.

## PC'de çalıştır

- `baslat.cmd` — pencere açmadan arka planda başlatır. `durdur.cmd` — durdurur.
- Ya da terminalde: `cd masa-paneli; python server\panel.py`
- Bilgisayarda: http://127.0.0.1:8765/

Notlar:
- İlk çalıştırmada `.env` içine `PANEL_TOKEN=...` üretilir (git dışı). Anahtarı değiştirmek için satırı sil, yeniden başlat.
- Yalnız `127.0.0.1` ve Tailscale IP'sini (100.x) dinler; Wi-Fi/dış ağa açık port yok. Tailscale kapalıysa 30 sn'de bir dener, açılınca kendisi bağlanır.
- Tailscale adresine ilk bağlanışta Windows Güvenlik Duvarı `python.exe` için izin sorabilir: yalnız **Özel ağ**'ı işaretle.

## Telefonda aç (bir kez)

1. PC'de Tailscale bağlı olsun (`tailscale status` "stopped" diyorsa uygulamadan Connect). Telefonda Tailscale uygulaması da bağlı olsun.
2. PC'de `eslestir.cmd`'ye çift tıkla: tarayıcıda 6 haneli, tek kullanımlık, 5 dk geçerli bir kod çıkar (bu sayfa yalnız PC'den açılır).
3. Telefonda Chrome'da **`https://<pc-adı>.<tailnet>.ts.net`** aç, kodu gir. Telefon bir yıl hatırlanır. 5 yanlış denemede kod iptal olur.
   Yedek adres: `http://<PC'nin Tailscale IP'si>:8765` (HTTPS'siz; çerez adrese bağlı olduğu için ayrıca eşlenir). Uzun yol: `...?t=ANAHTAR`, ANAHTAR = `.env`'deki `PANEL_TOKEN`.
4. Chrome ⋮ → **Uygulamayı yükle** (HTTPS'de gerçek uygulama olarak kurulur, tam ekran açılır).
5. Ekran: HTTPS adresinde panel açıkken ekranı kendisi açık tutar (Wake Lock). Yedek HTTP adresinde bu yok; orada Geliştirici seçenekleri → **Uyanık kal** kullan.
6. İsteğe bağlı: Ayarlar → Ekran → parlaklığı düşür; gece modu zaten karartır.

### HTTPS — `tailscale serve` (26 Kas 2026'da açıldı)
`tailscale serve --bg 8765` paneli yalnız tailnet'te `https://<pc-adı>.<tailnet>.ts.net/` adresinden sunar (Tailscale sertifikası; dışarıya kapalı). Kapatmak: `tailscale serve --https=443 off`. Durum: `tailscale serve status`.
Vekil istekleri 127.0.0.1'den gelir ama `X-Forwarded-*` / `Tailscale-User-*` başlıkları taşır; sunucu bunları asla "yerel" saymaz, her zaman eşleme/anahtar ister. Yalnız HTTPS kullanmak istersen `config.json`'da `"bind_tailscale": false` yap.

## Ayarlar — `config.json`
| Alan | Anlamı |
|---|---|
| `port` | 8765 |
| `bind_tailscale` | Tailscale IP'sini de dinle |
| `local_no_token` | Aynı PC'deki tarayıcı (127.0.0.1, yerel Host, vekil başlığı yok) anahtarsız girer |
| `art_lookup` | Spotify kapak vermezse sanatçı + şarkı adıyla Deezer/iTunes'tan kapak arar (yalnız bu iki metin gider; `false` = kapalı) |
| `phone_urls` | Eşleme sayfasında gösterilen telefon adresleri (ilk = önerilen); kişisel olduğu için `config.local.json`'a yaz |
| `shortcuts` | `{id, label, target, icon?, color?}`; `target` = exe, klasör ya da `spotify:` gibi URI (`%USERPROFILE%` açılır) |

Kişisel ayarlar `config.local.json`'a (git dışı) yazılır; oradaki alanlar `config.json`'un üstüne geçer. Örnek:

```json
{ "phone_urls": ["https://<pc-adı>.<tailnet>.ts.net", "http://100.x.y.z:8765"] }
```

## Kendi temanı yap — `web/tema/`
Varsayılan görünüm amber/siyah "Masa Paneli". `web/tema/` git dışıdır: oraya bir `tema.css` koyarsan varsayılanın üstüne yüklenir (renkler, yazı tipleri, arka plan görselleri; görselleri de aynı klasöre koy, `url("/tema/resim.webp")` ile kullan). Marka adını değiştirmek için: `.brandName{display:none} .brand::after{content:"Benim Panelim"}`. Dosya yoksa varsayılan tema kullanılır.

## Açılışta başlatma
Kurulu: `Win+R` → `shell:startup` → **Masa Paneli** kısayolu (`pythonw server\panel.py`, pencere açmaz). Kaldırmak için kısayolu sil. Tailscale panelden sonra açılsa da sunucu 30 sn içinde bağlanır.

## Bilinenler
- Kapak resmi Windows medya oturumundan (SMTC) okunur. Spotify bazı parçalarda kapak vermez; o zaman `art_lookup` ile internetten aranır, o da bulamazsa şarkı adından renkli bir kapak çizilir.
- Medya kontrolü Windows'un medya oturumu üzerinden (SMTC); yardımcı çökerse medya tuşlarına düşer.
- Süreç listesi korumalı sistem süreçlerini (ör. Defender) göremez; yönetici izni istemez.

## Dosyalar
`server/panel.py` sunucu (metrik, SSE, kontroller) · `server/media.ps1` medya + ses yardımcısı (SMTC, Core Audio) · `web/` arayüz (index, app.js, style.css + live.css, manifest, sw.js, ikon, `tema/` git dışı görseller) · `baslat.cmd`, `durdur.cmd`, `eslestir.cmd`
