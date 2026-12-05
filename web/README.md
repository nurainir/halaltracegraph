# HalalTrace Graph, UI WASM

Engine Relate (`@relate/relate-wasm` 1.5.0, Apache-2.0) berjalan di tab browser. Tanpa server, tanpa jaringan saat query.

## Jalankan
    python halaltrace.py export          # (opsional) regenerasi web/data.json dari sumber Python
    python -m http.server 8000 -d web    # lalu buka http://localhost:8000

Harus lewat HTTP (bukan file://) karena browser memuat `relate_bg.wasm` dan `data.json` dengan fetch.

## Isi
- `data.json`    seed, skema, tool Cypher, dan template tracer; diekspor dari `halaltrace.py` (sumber tunggal).
- `app.js`       port tracer + aturan verdict, query, graf SVG, panel audit.
- `vendor/`      salinan lokal paket WASM (ganti dengan `npm i @relate/relate-wasm` bila perlu).

## Catatan
- Database in-memory; "Pulihkan data" memanggil `db.reset()`. Penyimpanan permanen OPFS butuh dedicated worker, belum dipakai.
- Semua data sintetis. Verdict adalah alat bantu audit berbasis aturan, bukan penetapan halal.
