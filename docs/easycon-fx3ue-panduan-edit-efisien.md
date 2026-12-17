# Panduan Efisien Edit Ladder PLC Easycon FX3UE

Panduan ini merangkum seluruh kegiatan, artefak ladder, dan praktik terbaik dari proses optimasi & pengembangan ladder pada PLC **Easycon FX3UE** (`192.168.1.10`, TCP `5556`) agar proses edit ladder berikutnya jauh lebih cepat, aman, dan bebas trial-and-error.

---

## 1. Ringkasan Kegiatan & Artefak Ladder di Repo Ini

Seluruh kode sumber ladder ber-komentar disimpan di folder `captures/` agar terdokumentasi di GitHub dan mudah di-diff antar versi:

| File | Deskripsi | Ukuran / Status |
| :--- | :--- | :--- |
| [easycon_fx3ue_optimized.txt](../captures/easycon_fx3ue_optimized.txt) | **Iterasi 1:** Optimasi scan time (`ANDP M8011`), perbaikan timer pH (`ANI T21`), polling RS485 terstruktur (`LDP M8013`), dan Auto-Priming PI Circulation Flow Control | 364 instruksi (3.390 byte), verified compile |
| [easycon_fx3ue_pid_v2.txt](../captures/easycon_fx3ue_pid_v2.txt) | **Iterasi 2 (Aktif):** Flow Interlock (`M150`), Split-Range Time-Proportional PID pH (`Y002`/`Y003`), Time-Proportional PID AB Mix (`Y000`), Sensor Glitch Guards, Auto-Priming PI Flow Control, RS485-1 & RS485-2 sequential polling, Soil Pots (`Y005`–`Y007`), Soil Pump (`Y010`), Grow Light (`Y001`) | 655 instruksi (5.686 byte), verified compile |

> [!NOTE]
> Backup biner (`.bin`) dan snapshot `.json` di folder `backups/` sengaja di-gitignore agar file biner besar tidak memenuhi repo GitHub, sementara file sumber `.txt` ber-komentar tetap di-commit ke GitHub.

---

## 2. Alur Kerja Cepat (Fast Edit-Compile-Upload Loop)

Agar tidak membuang waktu membuka GX Works2 atau memperbaiki error langsung di PLC hidup, gunakan alur 5 langkah berikut:

```mermaid
flowchart LR
    A["1. Backup PLC<br/>(ladder easycon backup)"] --> B["2. Duplikasi & Edit .txt<br/>(beri komentar # ...)"]
    B --> C["3. Dry-Run Compile<br/>(tanpa --yes)"]
    C --> D["4. Upload Live<br/>(dengan --yes)"]
    D --> E["5. Verifikasi Status & Register<br/>(status / read)"]
    E -- "Jika ada masalah" --> F["Rollback 1 Perintah<br/>(ladder easycon restore)"]
```

### Langkah 1 — Selalu Backup Sekali Sebelum Sesi Edit
```bash
ladder easycon backup backups/easycon_fx3ue_pre_edit_$(date +%Y%m%d).bin --host 192.168.1.10
```

### Langkah 2 — Edit File Sumber `.txt` Ber-Komentar (Jangan Edit Hasil Dekompilasi Mentah)
Selalu mulai dari file `.txt` terakhir yang sudah rapi dan ber-komentar (misalnya menyalin `captures/easycon_fx3ue_pid_v2.txt` ke versi baru):
```bash
cp captures/easycon_fx3ue_pid_v2.txt captures/easycon_fx3ue_v3.txt
```
Mengedit file `.txt` ber-komentar jauh lebih cepat daripada membaca ulang hasil `ladder easycon ladder` mentah karena blok logika, arti register, dan kompatibilitas HMI sudah tercatat.

### Langkah 3 — Dry-Run Compile Lokal (Tanpa `--yes`)
```bash
ladder easycon upload captures/easycon_fx3ue_v3.txt --host 192.168.1.10
```
Perintah ini mengompilasi mnemonik menjadi bytecode FX3U 16-bit LE, melakukan round-trip decode check, dan memastikan **0 token tidak dikenal** sebelum menyentuh PLC.

### Langkah 4 — Live Upload (`--yes`)
```bash
ladder easycon upload captures/easycon_fx3ue_v3.txt --host 192.168.1.10 --yes
```
`ladder` otomatis menjalankan urutan aman GX Works2:
`STOP (M8037)` → `Write Mode (M8118)` → `Erase` → `E11 (chunk 254 byte)` → `Exit Write Mode` → `Commit Flash (B + EEA2001FFFF)` → `RUN` → `Status & Readback Verification`.

### Langkah 5 — Verifikasi Cepat & Rollback Instan
```bash
# Cek CPU dalam keadaan RUN dan bebas fault
ladder easycon status --host 192.168.1.10

# Cek nilai register penting (contoh: D840 pH, D960 EC/TDS, D1150 flow)
ladder easycon read D 840 --count 2 --host 192.168.1.10
ladder easycon read D 1150 --count 2 --host 192.168.1.10
```
Jika terjadi perilaku yang tidak diinginkan, kembalikan program sebelumnya dalam 1 perintah:
```bash
ladder easycon restore backups/easycon_fx3ue_pre_edit_YYYYMMDD.bin --host 192.168.1.10 --yes
```

---

## 3. Peta Alokasi Alamat Aktif (`easycon_fx3ue_pid_v2.txt`)

Gunakan peta ini saat menambah sensor, aktuator, atau parameter baru agar **tidak bentrok** dengan HMI/Website maupun logika kontrol yang sudah berjalan:

| Kategori | Alamat Terpakai | Fungsi di Ladder v2 |
| :--- | :--- | :--- |
| **Input (`X`)** | `X000`, `X004` | `X000` = Pulse Flow Sensor (`C235`), `X004` = E-Stop |
| **Output (`Y`)** | `Y000`–`Y003`, `Y005`–`Y007`, `Y010` | `Y000` = AB Mix, `Y001` = Grow Light, `Y002` = pH Up, `Y003` = pH Down, `Y005`–`Y007` = Soil Pot 1–3, `Y010` = Soil Pump |
| **Master & Interlock (`M`)** | `M10`, `M40`, `M100`, `M111`, `M150`–`M152` | `M10` = Hydro Enable, `M40` = Soil Enable, `M100`/`M111` = Disable flags, `M150` = Flow Interlock (`D1150 >= 1.0`) |
| **RS485 Polling (`M`)** | `M120`–`M123` | Sequential polling RS485-1 |
| **Status & Guard (`M`)** | `M171`–`M183`, `M207`–`M211`, `M800`–`M812` | Glitch guard pH, inisialisasi PID, dan flag kompatibilitas HMI (`M800..M802`, `M810..M812`) |
| **Analog & Sensor (`D`)** | `D0..`, `D300`–`D360`, `D400`–`D440`, `D500`–`D540`, `D600`–`D640`, `D700`–`D740`, `D800`–`D840`, `D950`–`D960`, `D1000`–`D1040`, `D1100`–`D1150` | Ch0 pH (`D800`/`D840`), RS485-2 EC/TDS (`D950`/`D960`), Ch2 Water Temp (`D1000`/`D1040`), Flow (`D1100`/`D1150`), Ch3–Ch7 (`D300`–`D740`) |
| **Parameter PID pH (`D`)** | `D1240`–`D1274` | Setpoint (`D1240`), gain, deadband (`D1248`), integral, dan `prev_pv` (`D1266`) |

---

## 4. Praktik Terbaik & Jebakan yang Wajib Dihindari

1. **Jangan jalankan scaling/konversi berat di setiap scan 1 ms:**
   Gunakan `ANDP M8011` (pulsa 10 ms) atau `LDP M8013` (pulsa 1 detik) untuk pembacaan analog (`RD3A`), konversi float, dan polling Modbus (`ADPRW`) agar scan time CPU tetap ringan dan komunikasi RS485 tidak bertabrakan.
2. **Lindungi parameter tuning HMI saat PLC reboot/upload:**
   Inisialisasi nilai default pada first scan (`LD M8002`) **hanya jika** register setpoint masih `0.0` (`ECMP D1240 E0.0 ...`), sehingga nilai tuning yang sudah diubah lewat HMI/Website tidak tertimpa.
3. **Cegah derivative kick pada PID:**
   Inisialisasi `prev_pv` dengan nilai PV valid pertama (memakai flag latch seperti `M211`) sebelum loop PID mulai menghitung turunan.
4. **Jangan sisipkan `NOP` (`0x0000`) sebelum `END`:**
   Easycon FX3UE memicu `M8065` (syntax error) jika ada `0x0000` berdiri sendiri sebelum `END`. Selalu akhiri file ladder dengan baris `END`.
5. **Gunakan `ladder` versi terbaru (commit `c291dd7` atau lebih baru):**
   Driver `ladder` sudah memperbaiki encoding 2-word GX Works2 untuk `RST T.../C...` dan coil `M8000+` (`E800`+).
6. **Perhatikan batas 6 socket W5500 pada TCP `5556`:**
   Jika menggunakan Python API, selalu gunakan `with EasyconFX3UEDriver(...) as plc:` agar koneksi langsung ditutup setelah selesai.

---

## 5. Referensi Lanjutan

- [Easycon FX3UE End-to-End Workflow](easycon-fx3ue-workflow.md) — Detail protokol wire-level (`E11`/`B`), Python API, dan MCP tools.
- [Easycon FX3UE Programming & Logic Reference](easycon-fx3ue-programming-manual.md) — Daftar lengkap instruksi yang didukung/tidak didukung, `RD3A`/`WR3A`, `ADPRW`, dan kode fault.
- [CLI & MCP Server Reference](cli-and-mcp.md) — Daftar lengkap perintah `ladder` CLI dan tool `ladder-mcp`.
