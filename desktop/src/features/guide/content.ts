import type { Lang } from "../../lib/i18n";

// Guide text per language. Inline markup: **bold**, `code`, [[Key]] for a keyboard key.
// Rendered by GuideView as React nodes (never as HTML), so the text cannot inject markup.

export type Block =
  | { kind: "p"; text: string; muted?: boolean }
  | { kind: "ol" | "ul"; items: string[] }
  | { kind: "dl"; items: [term: string, description: string][] };

export type Section = { id: string; title: string; blocks: Block[] };

const en: Section[] = [
  {
    id: "start", title: "Getting started", blocks: [
      { kind: "ol", items: [
        "Open **Search**, type an artist name and press **Search**. Albums come from the iTunes catalog.",
        "Pick an album. Its songs appear, with the ones you don't have yet already ticked.",
        "Press **Download**. Each song is found on YouTube, saved as M4A, and tagged with cover art and lyrics.",
        "Open **Library**, pick the album, then pick a song. **Now Playing** opens with the lyrics.",
      ] },
      { kind: "p", muted: true, text: "The dot at the top right shows the download engine. \"Starting…\" for a few seconds after launch is normal." },
    ],
  },
  {
    id: "download", title: "Downloading albums", blocks: [
      { kind: "ul", items: [
        "**Queue:** you can press Download on more albums while one is running. They wait in **Downloads** and run one at a time, in order.",
        "**Stop:** \"Stop after this song\" finishes the current song first, so no half file is left behind. \"Remove\" takes a waiting album out of the line.",
        "**Already have it:** songs on disk are skipped. Songs found in another album of the same artist are not ticked, to avoid duplicates; tick them if you want them anyway.",
        "**Two-disc albums:** files are named `1-01`, `2-01` so discs never overwrite each other.",
      ] },
    ],
  },
  {
    id: "status", title: "What each status means", blocks: [
      { kind: "dl", items: [
        ["Searching YouTube · Downloading · Fetching lyrics · Writing tags", "The song is being processed. Each step usually takes a few seconds."],
        ["Done", "Saved and tagged. If it also says \"Uncertain YouTube match\", the best result didn't look like a clear match (different length, or a title such as \"live\" or \"cover\"). Listen to it; if it's wrong, see the next section."],
        ["Already on disk", "The file was there before, so nothing was downloaded."],
        ["Not found on YouTube", "The search worked but returned nothing for that title. Common for interludes, bonus tracks and regional releases."],
        ["Failed", "Something went wrong, and the reason is shown under the song: no internet, YouTube asking to sign in, or YouTube limiting requests. Wait a minute and press **Retry**."],
      ] },
    ],
  },
  {
    id: "fix", title: "Fixing a wrong or missing song", blocks: [
      { kind: "ol", items: [
        "Find the right video on YouTube in your browser and copy its link (it starts with `https://www.youtube.com/` or `https://youtu.be/`).",
        "In Search, next to the song, press **Use a link**, paste the link and press **Download**.",
        "The old file is replaced only after the new one has downloaded completely.",
      ] },
      { kind: "p", muted: true, text: "Only YouTube links are accepted. Other sites and local files are refused on purpose." },
    ],
  },
  {
    id: "player", title: "Playing music", blocks: [
      { kind: "ul", items: [
        "**Now Playing:** pick a song in Library, or click the song in the player bar. The cover is on the left and the lyrics on the right; the line being sung lights up from dim to bright as it's sung. Click a line to jump there.",
        "**Controls** in the bar at the bottom: play/pause, stop, previous, next, seek and volume. Previous restarts the song if it has played more than 3 seconds.",
        "**Shuffle** mixes the queue but keeps the current song playing. **Repeat** cycles: off → whole queue → this song.",
        "**Queue:** \"Add to queue\" puts songs at the end. Open the queue panel to jump to or remove a song.",
        "**Keys:** [[Space]] play/pause, [[Ctrl]]+[[→]] next, [[Ctrl]]+[[←]] previous. Your keyboard's media keys work too.",
        "Scrolling the lyrics by hand pauses the auto-follow for a few seconds.",
      ] },
    ],
  },
  {
    id: "settings", title: "Folder, quality and language", blocks: [
      { kind: "ul", items: [
        "Change the music folder in **Settings**. A whole drive or your home folder itself can't be chosen; pick a folder inside it.",
        "The folder can't change while downloads run, so an album never ends up split across two folders.",
        "Songs already downloaded stay in the old folder. Move them yourself if you want them in the new one.",
        "**Language:** Bahasa Indonesia or English, in Settings. Messages that come from YouTube itself stay in English.",
      ] },
    ],
  },
  {
    id: "trouble", title: "Troubleshooting", blocks: [
      { kind: "dl", items: [
        ["\"Download engine stopped\"", "Close and reopen the app. If it keeps happening, your antivirus may be blocking `musyric-sidecar.exe`."],
        ["Every song fails with \"sign in to confirm you're not a bot\"", "YouTube is limiting this connection. Wait and retry later, or switch networks."],
        ["Searches fail on a new computer", "YouTube needs a JavaScript runtime: install Node.js or Deno, then restart the app."],
        ["A song won't play", "Its file was moved, renamed or deleted. Download the album again from Search."],
        ["No lyrics", "LRCLIB had no lyrics for that song when it was downloaded."],
        ["Windows warns about the installer", "The installer isn't code-signed yet. Choose \"More info\" → \"Run anyway\" only if you got it from a source you trust."],
      ] },
    ],
  },
  {
    id: "fair", title: "Fair use", blocks: [
      { kind: "p", text: "Download only music you have the right to keep, and respect artists' copyright and YouTube's terms where you live." },
    ],
  },
];

const id: Section[] = [
  {
    id: "start", title: "Mulai", blocks: [
      { kind: "ol", items: [
        "Buka **Cari**, ketik nama artis, lalu tekan **Cari**. Album diambil dari katalog iTunes.",
        "Pilih album. Lagunya muncul, dan yang belum Anda punya sudah dicentang.",
        "Tekan **Unduh**. Setiap lagu dicari di YouTube, disimpan sebagai M4A, dan diberi sampul serta lirik.",
        "Buka **Pustaka**, pilih album, lalu pilih lagu. **Layar putar** terbuka bersama liriknya.",
      ] },
      { kind: "p", muted: true, text: "Titik di kanan atas menunjukkan mesin unduh. \"Menyalakan…\" selama beberapa detik setelah dibuka itu normal." },
    ],
  },
  {
    id: "download", title: "Mengunduh album", blocks: [
      { kind: "ul", items: [
        "**Antrean:** Anda bisa menekan Unduh di album lain selagi satu album berjalan. Album menunggu di **Unduhan** dan diproses satu per satu, sesuai urutan.",
        "**Berhenti:** \"Berhenti setelah lagu ini\" menyelesaikan lagu yang sedang jalan dulu, jadi tidak ada file setengah jadi. \"Hapus dari antrean\" mengeluarkan album yang masih menunggu.",
        "**Sudah punya:** lagu yang sudah ada di disk dilewati. Lagu yang ada di album lain dari artis yang sama tidak dicentang, supaya tidak dobel; centang kalau tetap mau.",
        "**Album dua disk:** file diberi nama `1-01`, `2-01` supaya disk tidak saling menimpa.",
      ] },
    ],
  },
  {
    id: "status", title: "Arti setiap status", blocks: [
      { kind: "dl", items: [
        ["Mencari di YouTube · Mengunduh · Mengambil lirik · Menulis tag", "Lagu sedang diproses. Tiap langkah biasanya beberapa detik."],
        ["Selesai", "Tersimpan dan diberi tag. Kalau ada tulisan \"Hasil YouTube kurang pasti\", hasil terbaik tidak tampak cocok (durasi berbeda, atau judul seperti \"live\" atau \"cover\"). Dengarkan; kalau salah, lihat bagian berikutnya."],
        ["Sudah ada di disk", "File-nya sudah ada sebelumnya, jadi tidak diunduh ulang."],
        ["Tidak ada di YouTube", "Pencarian berjalan tetapi tidak ada hasil untuk judul itu. Sering terjadi pada interlude, bonus track, dan rilisan regional."],
        ["Gagal", "Ada yang salah, dan alasannya tampil di bawah lagu: tidak ada internet, YouTube minta login, atau YouTube membatasi permintaan. Tunggu sebentar lalu tekan **Coba lagi**."],
      ] },
    ],
  },
  {
    id: "fix", title: "Memperbaiki lagu yang salah atau hilang", blocks: [
      { kind: "ol", items: [
        "Cari video yang benar di YouTube lewat browser, lalu salin tautannya (diawali `https://www.youtube.com/` atau `https://youtu.be/`).",
        "Di Cari, di sebelah lagu, tekan **Pakai tautan**, tempel tautannya, lalu tekan **Unduh**.",
        "File lama baru diganti setelah file baru selesai terunduh penuh.",
      ] },
      { kind: "p", muted: true, text: "Hanya tautan YouTube yang diterima. Situs lain dan file lokal sengaja ditolak." },
    ],
  },
  {
    id: "player", title: "Memutar musik", blocks: [
      { kind: "ul", items: [
        "**Layar putar:** pilih lagu di Pustaka, atau klik lagu di bilah pemutar. Sampul ada di kiri dan lirik di kanan; baris yang sedang dinyanyikan menyala dari redup ke terang mengikuti nyanyian. Klik baris untuk lompat ke sana.",
        "**Kontrol** di bilah bawah: putar/jeda, stop, sebelumnya, berikutnya, geser posisi, dan volume. Sebelumnya mengulang lagu bila sudah diputar lebih dari 3 detik.",
        "**Acak** mengacak antrean tetapi lagu yang sedang diputar tetap jalan. **Ulang** berganti: mati → seluruh antrean → lagu ini.",
        "**Antrean:** \"Tambah ke antrean\" menaruh lagu di akhir. Buka panel antrean untuk lompat ke lagu atau menghapusnya.",
        "**Tombol:** [[Spasi]] putar/jeda, [[Ctrl]]+[[→]] berikutnya, [[Ctrl]]+[[←]] sebelumnya. Tombol media di keyboard juga berfungsi.",
        "Menggulir lirik secara manual menghentikan ikut-otomatis selama beberapa detik.",
      ] },
    ],
  },
  {
    id: "settings", title: "Folder, kualitas, dan bahasa", blocks: [
      { kind: "ul", items: [
        "Ganti folder musik di **Pengaturan**. Drive utuh atau folder pengguna itu sendiri tidak bisa dipilih; pilih folder di dalamnya.",
        "Folder tidak bisa diganti selama unduhan berjalan, supaya satu album tidak terpecah di dua folder.",
        "Lagu yang sudah diunduh tetap di folder lama. Pindahkan sendiri kalau ingin di folder baru.",
        "**Bahasa:** Bahasa Indonesia atau English, di Pengaturan. Pesan yang berasal dari YouTube tetap berbahasa Inggris.",
      ] },
    ],
  },
  {
    id: "trouble", title: "Mengatasi masalah", blocks: [
      { kind: "dl", items: [
        ["\"Mesin unduh berhenti\"", "Tutup lalu buka lagi aplikasinya. Kalau terus terjadi, antivirus mungkin memblokir `musyric-sidecar.exe`."],
        ["Semua lagu gagal dengan \"sign in to confirm you're not a bot\"", "YouTube sedang membatasi koneksi ini. Tunggu lalu coba lagi nanti, atau ganti jaringan."],
        ["Pencarian gagal di komputer baru", "YouTube butuh runtime JavaScript: pasang Node.js atau Deno, lalu buka ulang aplikasinya."],
        ["Lagu tidak mau diputar", "File-nya dipindah, diganti nama, atau dihapus. Unduh ulang albumnya dari Cari."],
        ["Tidak ada lirik", "LRCLIB tidak punya lirik untuk lagu itu saat diunduh."],
        ["Windows memperingatkan soal installer", "Installer belum ditandatangani. Pilih \"More info\" → \"Run anyway\" hanya kalau Anda mendapatkannya dari sumber tepercaya."],
      ] },
    ],
  },
  {
    id: "fair", title: "Penggunaan yang wajar", blocks: [
      { kind: "p", text: "Unduh hanya musik yang berhak Anda simpan, dan hormati hak cipta artis serta ketentuan YouTube di tempat Anda." },
    ],
  },
];

export const GUIDE: Record<Lang, Section[]> = { en, id };
