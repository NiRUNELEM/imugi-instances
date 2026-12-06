# Imugi Instances

[English](README.md) | **ภาษาไทย**

คลังสูตร Instance ของเกมและภาพปก/ไอคอนเริ่มต้นสำหรับ [Imugi Hub](https://github.com/NiRUNELEM/imugi-hub) (ไม่มีไฟล์เกม พาธเครื่องส่วนตัว หรือแพ็กภาษาแนบอยู่)

## เกมที่มีในคลัง

| เกม | เซิร์ฟเวอร์ | ไดรเวอร์ / Patcher Add-on | ไฟล์ |
| :--- | :--- | :--- | :--- |
| Azur Promilia | JP, TW | `addon` (`imugi-toolkit` · YooAsset 2.3.1) | [`games/azur-promilia/`](games/azur-promilia/) |

ไฟล์สูตร Instance เก็บเฉพาะข้อมูลพื้นฐาน กฎค้นหาโฟลเดอร์เกม และการตั้งค่าไดรเวอร์เท่านั้น ไม่มีไฟล์ตัวเกมหรือไฟล์ภาษาแนบมาด้วย

## รูปแบบไฟล์สูตร (`addon` Driver)

การตั้งค่าเฉพาะเอนจินจะอยู่ใน `driver_config` และถูกส่งต่อไปยัง `patcher_addon` ที่กำหนดไว้ในขั้นตอน Staged Commit:

```json
{
  "id": "azur-promilia-jp",
  "game_key": "azur-promilia",
  "server": "JP",
  "display_name": "Azur Promilia (JP)",
  "pack_version": "1.1.0",
  "package_driver": "addon",
  "table_driver": "none",
  "patcher_addon": "imugi-toolkit",
  "driver_config": {
    "engine": "yooasset_v231",
    "source_lang": "jp",
    "vstring_package": "raw_base_package",
    "table_package": "raw_streaming_package",
    "default_package": "default_package",
    "static_package": "static_package"
  },
  "executable_name": "AzurPromiliaJP.exe",
  "data_dir_name": "AzurPromiliaJP_Data"
}
```

## โครงสร้างไฟล์

```text
imugi-instances/
├── README.md
├── README.th.md
├── SECURITY.md
├── SECURITY.th.md
├── instances_catalog.json
└── games/
    └── <game_key>/
        ├── assets/
        │   ├── <server>-cover.webp
        │   └── <server>-icon.png
        └── <server>.json
```

แต่ละรายการใน `instances_catalog.json` (และ `<server>.json`) สามารถระบุ `cover_file`, `icon_file`, `cover_version` และ `icon_version` ใน origin เดียวกันได้ (รองรับ PNG, WebP, JPG, BMP; ไอคอนไม่เกิน 2048px / 8 MB, ภาพปกไม่เกิน 16384px / 50 MB) โดยภาพที่ผู้ใช้ตั้งเองใน `custom/` จะมีสิทธิ์เหนือกว่าและไม่ถูกทับเมื่ออัปเดต

## การใช้งาน

ตั้งค่าเริ่มต้นไว้ใน [Imugi Hub](https://github.com/NiRUNELEM/imugi-hub/releases/latest) แล้ว หรือเพิ่ม URL เองได้ที่ **ตั้งค่า > แหล่งข้อมูล > Instance (Settings > Sources > Instances)**:

```text
https://raw.githubusercontent.com/NiRUNELEM/imugi-instances/main/instances_catalog.json
```

## Repositories

- **App:** [NiRUNELEM/imugi-hub](https://github.com/NiRUNELEM/imugi-hub) ([Releases](https://github.com/NiRUNELEM/imugi-hub/releases/latest))
- **Instances:** [NiRUNELEM/imugi-instances](https://github.com/NiRUNELEM/imugi-instances)
- **Language Packs:** [NiRUNELEM/imugi-lang-packs](https://github.com/NiRUNELEM/imugi-lang-packs)
- **Add-ons:** [NiRUNELEM/imugi-addons](https://github.com/NiRUNELEM/imugi-addons)

## ความปลอดภัย

ดูรายละเอียดเวอร์ชันที่รองรับ กลไกการตรวจสอบฝั่งไคลเอ็นต์ ขอบเขตความไว้วางใจ และช่องทางแจ้งช่องโหว่ได้ที่ [SECURITY.th.md](SECURITY.th.md) ([English Security Policy](SECURITY.md))

## ใบอนุญาตและข้อสงวนสิทธิ์

ไฟล์สูตร Instance JSON และ metadata ของแคตตาล็อกอยู่ภายใต้ [MIT License](LICENSE) รีโพนี้ไม่แจกไฟล์รันเกม ไฟล์เกมต้นฉบับ คีย์ถอดรหัส หรือแพ็กภาษา ชื่อเกม เครื่องหมายการค้า และภาพปก/ไอคอนตัวอย่างเป็นลิขสิทธิ์ของเจ้าของสิทธิ์นั้นๆ
