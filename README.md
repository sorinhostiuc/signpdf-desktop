# SignPDF

Aplicație desktop cross-platform pentru **semnarea digitală a documentelor PDF** cu ștampilă vizuală configurabilă și semnătură criptografică.

---

## Funcționalități principale

### Semnare digitală
- **Semnătură criptografică PAdES** — conformă cu standardul european eIDAS
- **Token** — compatibil cu DigiSign, eToken, SafeNet, IDPrime
- **Digital** — semnare cu certificat local (.p12, .pfx)
- **Timestamp TSA** — marcaj temporal de la servere publice (DigiCert, Sectigo, etc.)
- **Profiluri PAdES** — Standard, timestamp obligatoriu, LTV obligatoriu, Calificat strict
- **Auto** — alege tokenul sau certificatul digital după prioritatea configurată, altfel aplică doar ștampila vizuală
- **Protecții pentru flux calificat** — blochează fallback-ul vizual, certificatele self-signed și modurile neimplementate când profilul strict este activ
- **Cloud/CSC** — autentificare și selectare certificat în interfață; semnarea PDF prin CSC nu este încă legată la motorul real

### Ștampilă vizuală
- **Designer interactiv** — editare vizuală cu previzualizare în timp real
- **5 preseturi incluse** — Standard, Oficial, Transparent, Compact, Minimal
- **Logo** — suport PNG, SVG, JPG; redimensionare și opacitate configurabile
- **Logo-uri multiple** — adăugați mai multe logo-uri pe aceeași ștampilă
- **Semnătură olografă** — imagine cu semnătura de mână (transparentă)
- **Text multi-linie** — font, mărime, culoare, stil (bold/italic) configurabile
- **Container** — bordură, fundal, padding, colțuri rotunjite, umbră
- **Variabile dinamice** — `{first_name}`, `{last_name}`, `{profile}`, `{date}`, `{time}`, `{title}`, `{organization}`, `{filename}`, `{page}`, `{pages}`

### Plasare inteligentă
- **Auto-detect** — caută numele semnatarului în textul PDF-ului și plasează ștampila relativ la acesta (dreapta, stânga, sus, jos)
- **Poziție fixă** — ancoră la colț (top-left, top-right, bottom-left, bottom-right, center) cu margini configurabile
- **Manual click-to-place** — în modul Manual, faceți clic în previzualizare pentru a planta ștampile; fiecare ștampilă poate fi mutată, redimensionată sau ștearsă
- **Overwrite original în Manual** — opțional, PDF-ul sursă poate fi suprascris după semnare reușită; fără bifă se creează o copie cu sufix configurabil
- **Per pagină** — poziții diferite pe pagini diferite
- **Selecție pagini** — toate, prima, ultima, pagină specifică, pagini alese manual, pagini cu text relevant sau cea mai bună potrivire
- **Căutare text în șabloane** — moduri complet/parțial, oricare/toate stringurile, cel mai bun bloc valid sau toate blocurile coerente

### Semnare batch
- **Fișiere multiple** — semnați zeci sau sute de documente dintr-o dată
- **Drag & drop** — trageți fișiere direct în fereastră
- **Conversie automată** — DOCX, DOC, ODT, XLSX, PPTX, RTF, TXT → PDF (via LibreOffice sau Python)
- **Progres vizual** — bară de progres cu detalii per fișier

### Profile și șabloane
- **Profile semnatari** — salvați mai multe identități (nume, titlu, organizație, certificat)
- **Șabloane de semnare** — configurări predefinite (ștampilă + mod semnare + plasare + căutare pagini + condiții)
- **Variante de nume** — pentru auto-detect (ex: „Popescu Ion", „I. Popescu", „POPESCU ION")
- **Condiții per șablon** — selectează automat comportamentul pe fișier: semnare sau omiterea fișierului, altă ștampilă, altă plasare, altă scală, alte pagini
- **Condiții după filename și/sau conținut PDF** — se pot combina subșiruri din numele fișierului cu texte căutate în PDF; textele multi-linie sunt acceptate între ghilimele

### Certificat digital
- **Generator integrat** — creați certificate auto-semnate .p12 direct din aplicație
- **Manager certificate** — vizualizare, selectare, ștergere certificate
- **Stocare securizată** — PIN-ul token-ului se păstrează în keyring-ul sistemului

---

## Instalare

### macOS (DMG)

1. Construiți `SignPDF-1.1.2-macOS.dmg` cu `./build_macos.sh --dmg` (vedeți secțiunea de build)
2. Deschideți DMG-ul și trageți `SignPDF.app` în Applications
3. La prima deschidere: **clic dreapta → Open** (sau System Settings → Privacy → Open Anyway)

### Din surse (orice platformă)

```bash
# Clonați sau descărcați proiectul
cd SignPDF

# Creați mediu virtual Python (3.11+)
python3 -m venv venv
source venv/bin/activate   # Linux/macOS
# venv\Scripts\activate    # Windows

# Instalați dependențele
pip install -e .

# Rulați
python run.py
```

### Dependențe opționale

- **LibreOffice** — pentru conversie fidelă DOCX/DOC/ODT → PDF
  - macOS: `brew install --cask libreoffice`
  - Windows: [libreoffice.org/download](https://www.libreoffice.org/download)
  - Linux: `sudo apt install libreoffice`

---

## Ghid de utilizare

### Prima configurare

La prima rulare, aplicația pornește cu setări implicite. Pașii recomandați:

1. **Creați un profil** — din bara laterală, apăsați „+" și completați:
   - Nume complet (va apărea pe ștampilă)
   - Titlu, organizație (opțional)
   - Variante de nume (pentru auto-detect)

2. **Configurați semnarea** (opțional):
   - În bara de semnare alegeți metoda:
     - *Auto* — alege automat între token și certificat digital, după prioritatea configurată
     - *Token* — conectare la token USB
     - *Digital* — selectați un fișier .p12/.pfx
     - *Cloud/CSC* — conectare la un serviciu CSC; în versiunea curentă semnarea PDF reală prin CSC nu este implementată
     - *Doar ștampilă vizuală* — fără semnătură criptografică
   - În **Settings** configurați prioritatea Auto, biblioteca token, TSA/LTV, profilul PAdES și sufixul pentru copiile manuale.

3. **Selectați sau personalizați o ștampilă** — din dropdown-ul „Ștampilă" sau deschideți Designer-ul (Ctrl+D)

### Semnarea documentelor

1. **Adăugați fișiere** — Ctrl+O, drag & drop, sau butonul „Adaugă fișiere"
2. **Alegeți modul de lucru**:
   - *Manual* — selectați ștampila, apoi faceți clic în previzualizare pentru fiecare poziție unde trebuie aplicată. Ștampilele plantate pot fi mutate, redimensionate și șterse din preview. Fiecare PDF din listă trebuie să aibă cel puțin o ștampilă plantată.
   - *Template* — selectați un șablon; acesta controlează ștampila, plasarea, paginile, condițiile și metoda de semnare
3. **Previzualizați** — clic pe un fișier pentru a vedea pagina și poziția calculată
4. **Ajustați dacă este nevoie** — în Manual puteți repoziționa direct în previzualizare; în Template modificați șablonul sau regula
5. **Apăsați SEMNEAZĂ** (Ctrl+Shift+S)

În **Manual**, opțiunea **Overwrite original** controlează numele rezultatului:
- bifat — PDF-ul original este înlocuit numai după ce semnarea a reușit într-un fișier temporar;
- debifat — PDF-ul semnat este salvat cu același nume în directorul selectat; dacă nu este ales un director separat, PDF-ul sursă este înlocuit în siguranță după semnare reușită.

În **Template**, se folosește directorul din șablon; dacă directorul este gol, rezultatul se salvează lângă fișierul sursă, cu același nume PDF. Pentru documente convertite din DOCX/XLSX/etc., aplicația nu suprascrie fișierul non-PDF original; creează PDF-ul semnat lângă sursă.

### Designer ștampilă (Ctrl+D)

Designer-ul controlează aspectul ștampilei, nu plasarea pe PDF. Plasarea se configurează în **Templates → Placement** sau se face direct în preview în modul **Manual**.

Designer-ul are 4 zone principale:
- **Text** — editare linii de text, font, culoare, aliniere
- **Container** — bordură, fundal, padding, colțuri rotunjite
- **Logo** — adăugare și configurare logo (+ logo-uri suplimentare)
- **Olograf** — imagine semnătură de mână

Din designer puteți **salva** ștampila cu un nume personalizat.

---

## Șabloane și căutare în PDF

În modul **Template**, câmpul **Pagini / Pages to search** decide unde se aplică ștampila:

| Mod | Ce face | Când îl folosiți |
|-----|---------|------------------|
| **Toate / Prima / Ultima** | Aplică ștampila pe paginile fixe indicate | Documente cu structură constantă |
| **Pagină specifică** | Aplică ștampila pe numărul de pagină ales | Contracte cu pagină de semnare cunoscută |
| **Manual** | Paginile sunt alese în previzualizare | Fișiere diferite, control pe fiecare document |
| **Pagini cu text relevant** | Semnează fiecare pagină care conține stringurile configurate | Trebuie semnate toate paginile/secțiunile unde apare un nume, cod sau label |
| **Cea mai bună potrivire** | Caută în tot PDF-ul, scorizează toate aparițiile și semnează o singură pagină/apariție: cea cu scorul cel mai mare | Numele apare de mai multe ori, dar semnătura trebuie pusă doar lângă zona cea mai probabilă de semnare |

Pentru **Pagini cu text relevant**, opțiunea **Potrivire text** controlează dacă se cere oricare sau toate stringurile și dacă potrivirea trebuie să fie completă sau poate fi parțială/OCR. Opțiunea **Apariții valide** controlează dacă se semnează cel mai bun bloc valid de pe pagină sau fiecare bloc local coerent.

### Condiții în șabloane

Condițiile se editează în **Templates → selectați șablonul → Conditions**. Ele sunt reguli per fișier aplicate peste template-ul de bază. Dacă nicio condiție nu se potrivește, se folosește template-ul de bază.

Flux recomandat:

1. Creați sau selectați un template de bază.
2. În tab-ul **Conditions**, apăsați **Add**.
3. Completați **Condition name** doar ca etichetă pentru listă. Acest câmp nu este folosit la potrivire.
4. Completați cel puțin unul dintre câmpurile de potrivire:
   - **Filename variants** — subșiruri căutate în numele fișierului, câte unul pe linie. Oricare variantă găsită este suficientă.
   - **PDF text variants** — texte căutate în conținutul PDF-ului, câte unul pe linie. Pentru blocuri multi-linie, puneți textul între ghilimele, de exemplu:

```text
"Antet document
semnătura comisiei"
```

5. Dacă sunt completate și **Filename variants** și **PDF text variants**, ambele trebuie să se potrivească. Lăsați un câmp gol ca să fie ignorat.
6. Alegeți **Match mode**:
   - **Contains** — condiția se activează când variantele sunt găsite;
   - **Does NOT contain** — condiția se activează când variantele nu sunt găsite.
7. Alegeți **Action**:
   - **Sign** — semnează fișierul și aplică override-urile din condiție;
   - **Skip** — lasă fișierul nesemnat și îl raportează ca omis.
8. Dacă **Action = Sign**, puteți suprascrie doar ce aveți nevoie: ștampilă, mod de plasare, parte/offset pentru auto-detect, ancoră/margini pentru fix, scală și pagini.

Prioritatea este numerică și contează doar când mai multe condiții se potrivesc aceluiași fișier. Câștigă valoarea mai mare: `20` bate `10`. La egalitate rămâne prima condiție potrivită. Condițiile noi primesc prioritate din 10 în 10; `0` este neutru, iar valorile negative sunt utile pentru fallback-uri.

Important pentru plasare: **PDF text variants** nu sunt doar criteriu de potrivire; când condiția folosește **Auto-detect**, ele devin și textul-țintă lângă care se plasează ștampila. **Filename variants** aleg condiția, dar nu sunt folosite ca țintă de plasare în PDF.

---

## Preseturi incluse

| Preset | Descriere | Plasare |
|--------|-----------|---------|
| **Standard** | Bordură albastră subțire, fundal alb, 3 linii text | Fix, stânga-sus |
| **Oficial** | Bordură albastră groasă, 5 linii (titlu + organizație), detaliat | Auto-detect, dreapta |
| **Transparent** | Fără bordură/fundal, text pe fundal transparent | Auto-detect, dreapta |
| **Compact** | Bordură subțire, o singură linie (nume — dată), mic | Fix, dreapta-jos |
| **Minimal** | Text simplu fără bordură, 2 linii | Fix, dreapta-jos |

Toate preseturile folosesc variabile dinamice (`{last_name}`, `{first_name}`, `{date}`, `{time}` etc.) care se completează automat la semnare.

---

## Variabile dinamice

Folosiți aceste variabile în textul ștampilei:

| Variabilă | Descriere | Exemplu |
|-----------|-----------|---------|
| `{profile}` | Numele complet afișat din profil | Popescu Ion |
| `{first_name}` | Prenumele din profil | Ion |
| `{last_name}` | Numele de familie din profil | Popescu |
| `{date}` | Data curentă (DD.MM.YYYY) | 07.02.2026 |
| `{time}` | Ora curentă (HH:MM) | 14:35 |
| `{datetime}` | Data și ora | 07.02.2026 14:35 |
| `{title}`, `{title2}` | Titlurile din profil | Director General |
| `{organization}`, `{org}` | Organizația din profil | Organizația Dvs. |
| `{email}` | Email din profil | ion@example.ro |
| `{reason}` | Motivul de semnare din profil/setări | Aprobare |
| `{filename}` | Numele fișierului curent | document.pdf |
| `{page}` | Numărul paginii curente | 3 |
| `{pages}` | Numărul total de pagini | 15 |
| `{department}` | Câmp custom din profil; numele variabilei este numele câmpului | IT |

---

## Scurtături tastatură

| Scurtătură | Acțiune |
|-----------|---------|
| **Ctrl+Z** | Undo |
| **Ctrl+Shift+Z** | Redo |
| **Ctrl+O** | Adaugă fișiere |
| **Delete** | Șterge fișierele selectate |
| **Ctrl+A** | Selectează toate fișierele |
| **Ctrl+B** | Arată/ascunde bara laterală |
| **Ctrl+D** | Deschide Designer ștampilă |
| **Ctrl+R** | Reîncarcă ștampilele |
| **Ctrl+S** | Salvează setările curente |
| **Ctrl+Shift+S** | Semnează documentele |
| **Ctrl+Shift+V** | Verifică semnături PDF |
| **Ctrl+,** | Setări |
| **Ctrl+Q** | Ieșire |
| **Ctrl+H** | Documentație |
| **F1** | Despre / Ajutor |
| **Ctrl+/** | Scurtături tastatură |

---

## Configurare token PKCS#11

### Bibliotecă PKCS#11

Setați calea în **Setări → Semnare → Bibliotecă PKCS#11**:

| Platformă | Cale tipică |
|-----------|-------------|
| macOS | `/usr/local/lib/libIDPrimePKCS11.dylib` sau `/usr/local/lib/libeToken.dylib` |
| Linux | `/usr/lib/libIDPrimePKCS11.so` sau `/usr/lib/libeToken.so` |
| Windows | `C:\Windows\System32\eToken.dll` sau `C:\Windows\System32\IDPrimePKCS11.dll` |

### Flux de semnare cu token

1. Conectați token-ul USB
2. Selectați modul „Token" în bara de semnare
3. La semnare, introduceți PIN-ul token-ului
4. (Opțional) Bifați „Reține PIN" pentru sesiunea curentă

---

## Conversie documente

SignPDF poate semna și documente non-PDF prin conversie automată:

| Format | Cu LibreOffice | Fără LibreOffice |
|--------|---------------|-----------------|
| DOCX, DOC | ✅ Conversie fidelă | ⚠ Text simplu |
| ODT | ✅ Conversie fidelă | ❌ Nu este suportat |
| XLSX | ✅ Conversie fidelă | ⚠ Tabel simplu |
| PPTX | ✅ Conversie fidelă | ❌ Nu este suportat |
| RTF, TXT | ✅ Conversie fidelă | ✅ Text simplu |

---

## Structura proiectului

```
SignPDF/
├── run.py                    # Punct de intrare
├── pyproject.toml            # Configurație proiect + dependențe
├── SignPDF.spec              # PyInstaller spec (macOS .app)
├── build_macos.sh            # Script build macOS
├── macos/                    # Entitlements pentru codesigning
├── src/
│   ├── main.py               # Inițializare aplicație Qt
│   ├── core/
│   │   ├── config.py          # Setări globale, preseturi ștampile
│   │   ├── signer.py          # Motor de semnare (orchestrator)
│   │   ├── pkcs11_manager.py  # Gestiune sesiune PKCS#11
│   │   ├── name_finder.py     # Căutare nume semnatari în PDF
│   │   ├── profiles.py        # Manager profile semnatari
│   │   ├── cert_generator.py  # Generator certificate .p12
│   │   ├── doc_converter.py   # Conversie DOCX/XLSX/etc → PDF
│   │   ├── i18n.py            # Traduceri RO/EN
│   │   ├── stamp/
│   │   │   ├── model.py       # Modele de date (StampConfig, etc.)
│   │   │   ├── renderer.py    # Randare vizuală ștampilă (PyMuPDF)
│   │   │   └── variables.py   # Substituție variabile dinamice
│   │   └── template/
│   │       └── templates.py   # Șabloane de semnare
│   ├── gui/
│   │   ├── main_window.py     # Fereastra principală
│   │   ├── pdf_preview_widget.py  # Previzualizare PDF cu ștampilă
│   │   └── designer/          # Designer ștampilă (tab-uri)
│   └── assets/
│       ├── icons/             # Icoane aplicație (.icns, .png)
│       ├── fonts/             # Fonturi personalizate
│       └── presets/           # Preseturi JSON adiționale
├── tests/                     # Teste unitare
├── dist/                      # Build output macOS (.app, .dmg)
└── dist_win/                  # Build output Windows (SignPDF.exe, installer)
```

---

## Dependențe

| Pachet | Rol |
|--------|-----|
| **PySide6** | Interfață grafică Qt 6 |
| **PyMuPDF** | Randare PDF, overlay vizual, extragere text |
| **pyhanko** | Semnătură digitală PAdES (B-T, B-LT) |
| **python-pkcs11** | Interfață token PKCS#11 (USB) |
| **cryptography** | Operații criptografice, certificat X.509 |
| **Pillow** | Procesare imagini (logo, semnătură olografă) |
| **keyring** | Stocare securizată PIN / parole |
| **python-docx** | Citire documente DOCX (fallback) |
| **openpyxl** | Citire foi de calcul XLSX (fallback) |
| **reportlab** | Generare PDF din text (fallback conversie) |
| **certifi** | Certificate CA pentru TSA timestamp |

---

## Build macOS (.app + DMG)

```bash
# Build simplu (fără semnare)
./build_macos.sh

# Build + DMG
./build_macos.sh --dmg

# Build + codesigning + DMG
./build_macos.sh --sign --identity="Developer ID Application: Nume (TEAM_ID)"

# Build + codesigning + notarizare + DMG
./build_macos.sh --notarize
```

### Variabile de mediu pentru notarizare

```bash
export CODESIGN_IDENTITY="Developer ID Application: Nume (TEAM_ID)"
export APPLE_TEAM_ID="XXXXXXXXXX"
export APPLE_ID="email@apple.com"
export APPLE_APP_PASSWORD="xxxx-xxxx-xxxx-xxxx"
```

---

## Date utilizator

Toate datele utilizatorului se stochează local în `~/.signpdf/`:

```
~/.signpdf/
├── config.json          # Setări aplicație
├── profiles.json        # Profile semnatari
├── active_profile.txt   # Profilul activ curent
├── stamps/              # Ștampile salvate (.json)
├── templates/           # Șabloane utilizator (.json)
├── certificates/        # Certificate .p12 generate
└── logs/                # Log-uri aplicație
```

Aplicația în sine **nu conține date personale**. Fiecare utilizator își creează propriile profile, ștampile și certificate.

---

## Licență

SignPDF este distribuit sub licența [GNU AGPL v3](LICENSE). © 2025-2026 Sorin Hostiuc.

Bibliotecile folosite își păstrează licențele proprii. PyMuPDF este publicat sub AGPL v3.

## Contribuitori

- Sorin Hostiuc, autor;
- Claude (Anthropic) și ChatGPT (OpenAI), asistență la scrierea codului.
