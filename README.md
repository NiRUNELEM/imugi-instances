# Imugi Instances

**English** | [ภาษาไทย](README.th.md)

Game instance recipes and optional bundled cover/icon artwork for [Imugi Hub](https://github.com/NiRUNELEM/imugi-hub) (no game files, local paths, or language packs).

## Included Games

| Game | Servers | Driver / Patcher Add-on | Files |
| :--- | :--- | :--- | :--- |
| Azur Promilia | JP, TW | `addon` (`imugi-toolkit` · YooAsset 2.3.1) | [`games/azur-promilia/`](games/azur-promilia/) |

Instance recipes contain metadata, path rules, and driver configuration only -- no game assets, binaries, or language files are bundled.

## Recipe Format (`addon` Driver)

Engine-specific patching configuration lives inside `driver_config` and is passed to the declared `patcher_addon` during staged commits:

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

## Layout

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

Each recipe entry in `instances_catalog.json` (and `<server>.json`) may include optional same-origin `cover_file`, `icon_file`, `cover_version`, and `icon_version` fields (PNG, WebP, JPG, or BMP; icons up to 2048px / 8 MB, covers up to 16384px / 50 MB). User customizations in `custom/` always take precedence and survive updates.

## Usage

Pre-configured in [Imugi Hub](https://github.com/NiRUNELEM/imugi-hub/releases/latest). Manual source URL (**Settings > Sources > Instances**):

```text
https://raw.githubusercontent.com/NiRUNELEM/imugi-instances/main/instances_catalog.json
```

## Repositories

- **App:** [NiRUNELEM/imugi-hub](https://github.com/NiRUNELEM/imugi-hub) ([Releases](https://github.com/NiRUNELEM/imugi-hub/releases/latest))
- **Instances:** [NiRUNELEM/imugi-instances](https://github.com/NiRUNELEM/imugi-instances)
- **Language Packs:** [NiRUNELEM/imugi-lang-packs](https://github.com/NiRUNELEM/imugi-lang-packs)
- **Add-ons:** [NiRUNELEM/imugi-addons](https://github.com/NiRUNELEM/imugi-addons)

## Security

See [SECURITY.md](SECURITY.md) ([นโยบายความปลอดภัยภาษาไทย](SECURITY.th.md)) for supported versions, client-side validation controls, trust boundaries, and vulnerability reporting.

## License & Disclaimer

Recipe JSON files and catalog metadata are licensed under the [MIT License](LICENSE). This repository does not bundle game executables, game archives, decryption keys, or language packs. Game titles, trademarks, and optional preview artwork belong to their respective copyright holders.
