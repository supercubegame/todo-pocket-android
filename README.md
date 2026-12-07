# 口袋待办 v1.2

口袋待办是一款离线运行的原生 Android 待办与个人记录应用。

## 截图

<p>
<img src="docs/screenshots/01-todos.png" alt="待办列表" width="200">
<img src="docs/screenshots/02-activity.png" alt="活动页面" width="200">
<img src="docs/screenshots/03-categories.png" alt="分类管理" width="200">
</p>
<p>
<img src="docs/screenshots/04-ledger.png" alt="活动账本" width="200">
<img src="docs/screenshots/05-note-image.png" alt="图文笔记" width="200">
<img src="docs/screenshots/06-backup.png" alt="备份页面" width="200">
</p>

截图来自 GitHub Actions 的 Android 模拟器验证过程，示例内容为合成数据。

## 可以做什么

- 添加、编辑、勾选和删除普通待办，并按全部、待办、已完成筛选。
- 创建分类和活动，修改分类名称，并用上移、下移调整分类顺序。
- 按活动记录每日状态，并查看活动的历史打卡记录。
- 在活动页面查看日历和多日期汇总，单独记录支出、退款、收入和预计金额。
- 为活动创建文字或图片笔记，按加入顺序查看内容块，编辑图片说明和私有属性。
- 从系统文件选择器加入 PNG 或 JPEG 图片，并在图片副本上生成裁剪或遮挡后的衍生图。
- 预览并分享选中的笔记内容，分享范围会排除未选中的私有图片。
- 将本机数据导出为完整备份，在恢复前查看各表数量并明确确认替换。

## 安装

1. 打开项目的 [Releases](https://github.com/supercubegame/todo-pocket-android/releases) 页面，在发布说明中找到已签名的 APK。
2. 下载发布说明中列出的 `PocketTodo-v1.2.apk`。如果 Releases 页面暂时没有此文件，说明正式发布包还没有上传。
3. Android 8.0 或更高版本才能安装此应用。
4. 第一次安装时，按系统提示允许当前浏览器或文件管理器安装未知来源应用。
5. 安装后应用名称为「口袋待办」。预览包名称为「口袋待办·预览」，可以与发布包并存。
6. 安装前请先核对下载文件的 SHA-256，应与发布说明中列出的值完全一致。

Linux：

```text
sha256sum PocketTodo-v1.2.apk
```

macOS：

```text
shasum -a 256 PocketTodo-v1.2.apk
```

Windows PowerShell：

```text
Get-FileHash .\PocketTodo-v1.2.apk -Algorithm SHA256
```

用 Android SDK 的 `apksigner` 检查发布证书：

```text
apksigner verify --print-certs PocketTodo-v1.2.apk
```

证书 SHA-256 指纹应为：
`D6:F2:82:50:87:E9:0A:73:E4:46:A5:04:7E:F3:5E:19:19:4C:C2:9A:A0:1D:08:D3:04:EE:22:64:9D:04:67:49`

## 隐私和数据

- 应用离线运行，不需要网络账户或云端同步。
- 应用不请求 Android 权限，备份和图片选择由系统文件选择器完成。
- 待办、活动、账目、打卡、笔记和图片副本保存在本机。
- 应用关闭系统自动备份，卸载前请自行导出需要保留的完整备份。
- 完整备份包含私有内容，且未加密，请像对待本机数据一样保管备份文件。

## 已知限制

- 当前验证只在 GitHub 托管的 Android API 26 和 API 34 模拟器上进行，不等同于真机验收。
- 当前版本不是应用商店上架承诺，也不代表所有设备、字体大小和生命周期场景都已验证。
- 没有云同步、账户、自动打卡、公式计算、汇率换算、OCR、视频或付费服务。
- 日历选择用于筛选和汇总，不会把多个日期变成一笔批量账目。
- 备份是替换式恢复，不是合并；恢复前必须查看数量并确认替换。
- 分享内容和完整备份用途不同，完整备份不能当作分享包。
- 图片导入、解码、缩略图、裁剪和遮挡仍受文件大小、格式和设备资源限制。
- 跨月、月末日期、闰年日期、大字体、生命周期、规模和真实照片场景仍需更多专项验证。

## 从源码构建

需要 Android SDK、JDK 17 和项目使用的 Gradle 环境。

在仓库根目录执行：

```text
gradle --no-daemon --console=plain assembleDebug assembleDebugAndroidTest lintDebug
```

要运行仓库中的快速 Java 验证，可执行：

```text
python3 tools/verify.py v12
```

调试构建的包名为 `com.supercubegame.pockettodo.v12.preview`。
发布构建使用的签名配置需要由构建环境提供，仓库不包含私钥。

## 验证资料

内部验证记录保存在 [docs/VERIFICATION.md](docs/VERIFICATION.md)。
它保留了本次源码副本中的原始验证 README，内容面向内部检查，不是安装说明。

## 版本信息

版本名称为 `1.2`，版本号为 `3`，最低 Android 版本为 `8.0`，目标 Android 版本为 `14`。
发布包应用 ID 为 `com.supercubegame.pockettodo.v12`。
