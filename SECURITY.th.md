# นโยบายความปลอดภัย (Security Policy)

[English](SECURITY.md) | **ภาษาไทย**

## ขอบเขตและเวอร์ชันที่รองรับ

นโยบายนี้ครอบคลุมไฟล์ metadata สูตร Instance และภาพประกอบในคลัง `NiRUNELEM/imugi-instances` (สาขา `main`):

| ส่วนประกอบ | สถานะการรองรับ | รายละเอียด |
| :--- | :--- | :--- |
| `instances_catalog.json` | รองรับ (`main`) | ดัชนีแคตตาล็อกหลัก (`imugi-instance-catalog-v1`) สำหรับ Imugi Hub `v1.x` (`v1.1.2+`) |
| `games/<game_key>/<server>.json` | รองรับ (`main`) | ไฟล์สูตร Instance (`addon` / `file_override` / `generic_unity`) |
| `games/<game_key>/assets/*` | รองรับ (`main`) | ภาพปก (`<= 50 MB`, `16384px`) และไอคอน (`<= 8 MB`, `2048px`) |

รีโพนี้เก็บเฉพาะข้อมูลกำหนดค่าและภาพประกอบเท่านั้น ไม่มีการเผยแพร่ไฟล์รันเกม ไฟล์ข้อมูลเกม คีย์ถอดรหัส หรือแพ็กภาษา

## มาตรการความปลอดภัยที่ตรวจสอบและใช้งานจริง

ก่อนนำเข้าหรือใช้งานข้อมูลจากรีโพนี้ Imugi Hub จะตรวจสอบความถูกต้องฝั่งไคลเอ็นต์ในทุกขั้นตอน:

- **HTTPS-Only และ Origin Isolation:** แหล่งแคตตาล็อกระยะไกลต้องใช้ `https://` เท่านั้น (บล็อก `http://`) และแคตตาล็อก `https://` จะไม่สามารถอ้างอิงข้ามไปยัง `file://` หรือ `http://` ได้ (`enforce_origin_isolation`)
- **ป้องกัน SSRF และการเปลี่ยนเส้นทาง (Redirect Guards):** ตัวตรวจ URL ปฏิเสธ backslash, อักขระควบคุม, ช่องว่าง, userinfo (`@`), ไอพีภายใน/loopback/link-local/CGNAT (รวมถึง IPv4-mapped IPv6 และรูปย่อ hex/octal/decimal) พร้อมตรวจสอบทุก redirect hop ทีละขั้น (จำกัดสูงสุด 5 hops, TLS 1.2+, จำกัดขนาด metadata 2 MB)
- **ตรึงโฮสต์เดียวกันสำหรับสูตรและภาพ (Same-Host Pinning):** พาธ `recipe_file`, `cover_file` และ `icon_file` ต้องอยู่บนโฮสต์เดียวกับแคตตาล็อกต้นทาง และห้ามมี `..` เพื่อไต่ระดับไดเรกทอรี
- **บล็อก UNC แบบผสม slash และ Device Path:** ปฏิเสธพาธเครือข่ายและพาธอุปกรณ์ Windows (`\\host\share`, `/\`, `\/`, `/?/unc/`, `\\.\`, `/??/`) รวมถึงโฟลเดอร์ระบบ Windows (`\Windows`, `\System32`, `\SysWOW64`, `\ProgramData`)
- **การตรวจ Schema และชื่อไฟล์ปฏิบัติการอย่างเข้มงวด:**
  - `GameInstance::validate()` บังคับให้ `id` ใช้ได้เฉพาะตัวอักษร ASCII/ตัวเลข/`-`/`_`, ใช้ไดรเวอร์ที่รองรับ (`addon`, `file_override`, `generic_unity`, `launcher_only`), `data_dir_name` ต้องเป็นชื่อโฟลเดอร์ชั้นเดียว (ห้ามมี `/`, `\`, `..`, `:`, หรือ NUL) และตรวจ `safe_child_path` สำหรับ `backup_dir` และ `launcher_config_file`
  - สูตรที่นำเข้าจะถูกล้างพาธเฉพาะเครื่องออก (`game_dir`, `game_exe`, `launcher_exe`, `languages`) และรีเซ็ต `backup_dir` เป็น `"backup"`
  - `validate_recipe_exe_names` และ `validate_launcher_exe` บล็อกอักขระ shell metacharacters, ตัวคั่นพาธ, โฟลเดอร์ระบบ Windows และไบนารี LOLBins (`cmd`, `powershell`, `pwsh`, `mshta`, `rundll32`, `regsvr32`, `msiexec`, `certutil` ฯลฯ)
- **ตรวจความถูกต้องของภาพและรักษาสิทธิ์ไฟล์ผู้ใช้:** ไอคอนและภาพปกจะถูกถอดรหัสและตรวจขนาด/ความละเอียดก่อนแคชใน `assets/shared/` และจะไม่เขียนทับไฟล์ที่ผู้ใช้กำหนดเองใน `custom/`

## ขอบเขตที่ไม่ครอบคลุมและความไว้วางใจของแหล่งข้อมูล

- **ความน่าเชื่อถือของไฟล์สูตร:** ไฟล์แคตตาล็อกและสูตร JSON ดึงผ่าน HTTPS โดยไม่มีลายเซ็นดิจิทัลแยกไฟล์ หากผู้ใช้เพิ่ม URL แคตตาล็อกจากภายนอกใน **Settings > Sources > Instances** ผู้ใช้ต้องพิจารณาความน่าเชื่อถือของเจ้าของรีโพนั้นด้วยตนเอง
- **ไบนารีของตัวเกม:** สูตรระบุเพียงชื่อไฟล์ `executable_name` และ `launcher_exe_name` โดย Imugi Hub ตรวจว่าเป็น `.exe` ในเครื่อง นอกโฟลเดอร์ระบบ และไม่ใช่ LOLBins แต่ไม่ได้ตรวจลายเซ็น Authenticode ของไฟล์ตัวเกมจากผู้พัฒนาภายนอก
- **ไม่ฉีดโค้ดและปกป้องไฟล์เกมต้นฉบับ:** Imugi Hub ไม่ใช้ DLL injection ไม่ติดตั้ง kernel driver และไม่แก้ไข Windows Registry เพื่อแพตช์เกม รวมถึงสำรองไฟล์เกมต้นฉบับแบบ content-addressed SHA-256 ก่อนเขียนไฟล์ทุกครั้ง

## การแจ้งช่องโหว่ด้านความปลอดภัย

หากพบช่องโหว่หรือปัญหาด้านความปลอดภัยใน `instances_catalog.json` โครงสร้างสูตร หรือการประมวลผลแคตตาล็อก:

- **แจ้งช่องโหว่แบบส่วนตัว (แนะนำ):** เปิดรายงานผ่าน GitHub Security Advisory ที่ [https://github.com/NiRUNELEM/imugi-instances/security/advisories/new](https://github.com/NiRUNELEM/imugi-instances/security/advisories/new)
- **บั๊กทั่วไปที่ไม่เป็นความลับ:** เปิด Issue ได้ที่ [https://github.com/NiRUNELEM/imugi-instances/issues](https://github.com/NiRUNELEM/imugi-instances/issues)

โปรดระบุไฟล์ที่ได้รับผลกระทบ ขั้นตอนการทำซ้ำ และผลลัพธ์ที่พบเทียบกับที่คาดไว้ ห้ามอัปโหลดไฟล์ตัวเกม ไฟล์ข้อมูลเกม คีย์ถอดรหัส พาธเครื่องส่วนตัว หรือ `.release-keys/`
