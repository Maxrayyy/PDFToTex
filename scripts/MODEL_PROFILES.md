# 服务器模型切换

`switch-model-profile.py` 从服务器私有配置目录读取 `profiles.json`，应用 `kimi` 或 `gpt` 配置。配置中的模型、接口和凭据引用按 env 文件分别管理；原 GPT 值引用服务器备份，不在仓库保存密钥。

```sh
python3 scripts/switch-model-profile.py status
python3 scripts/switch-model-profile.py kimi
python3 scripts/switch-model-profile.py gpt
```

默认配置目录：`/srv/pdftotex/data/config/model-profiles`，可用 `--config-dir` 指定。服务器已安装同等入口 `pdftotex-model`，以 root 运行。

切换前在私有 `history` 目录备份原 env，写入保留原文件属主和权限。只影响新建容器，不重启现有容器。Kimi 配置支持 `KIMI_THINKING=enabled|disabled`；该参数只传给 Kimi 请求，不改变 GPT 参数。
