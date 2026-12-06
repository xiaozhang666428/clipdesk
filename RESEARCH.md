# 多平台视频投稿工具调研

核对日期为 2026-12-06。以下结论来自项目维护者公开的仓库、实现入口和平台官方文档。仓库声称支持的功能与本次 ClipDesk 的实测范围分别列在此文和 README 中。

## 选型

| 项目 | 查到了什么 | 对本工具的决定 |
|---|---|---|
| social-auto-upload | README 列有七个目标平台及各自入口。CLI 和 uploader 分层，各平台实现方式有差异，例如 B站路径会使用 biliup。问题区能看到上传进度停滞、封面及标签适配的维护成本。[仓库及能力表](https://github.com/dreammis/social-auto-upload) · [问题记录](https://github.com/dreammis/social-auto-upload/issues) | 最接近目标的现成项目。借鉴按平台拆分的组织方式，自行实现可见浏览器、分项快照和人工回执。 |
| MediaCrawler / MediaCrawlerPro | 原项目用途是数据采集。仓库和组织现均公告停止维护与源码分发。在其上游没有核实到当前可用的官方发布模块。[MediaCrawler](https://github.com/NanmiCoder/MediaCrawler) · [组织公告](https://github.com/MediaCrawlerPro) | 排除作为运行依赖。独立发布项目需逐个核对与上游的关系。 |
| One Publish（onepubli.sh） | 官方说明展示从 Notion 向 DEV、Hashnode、Medium、Ghost 等发布文章。此次检索未核实该产品有覆盖七个平台的视频开源实现；其他同名产品不能据此推断。[产品文档](https://docs.onepubli.sh/) | 参考“一份内容、多目标”的交互。 |
| multi-publisher（atxinsky） | 仓库描述了本地桌面、平台账号、逐任务状态和浏览器上传工作流。[中文 README](https://github.com/atxinsky/multi-publisher/blob/main/README.zh-CN.md) | 可作为国内平台桌面产品的比较对象。 |
| xiaohongshu-mcp | 源码里可以定位到具体的 publish_with_video 工具注册，适合核对单平台上传是否确有实现。此项目与 MediaCrawler 的上游归属未建立。[工具注册代码](https://github.com/xpzouying/xiaohongshu-mcp/blob/main/mcp_server.go) | 作为独立的小红书发布实现参考。 |

ClipDesk 自行实现队列与适配器，没有打包上述第三方项目。选择官方接口的依据是开发者能否获得授权、是否有明确回执，以及接口是否适用于本地桌面工具。

## 七个平台的官方路径

| 平台 | 接入条件及官方证据 | 本版路径 |
|---|---|---|
| YouTube | Data API 支持桌面 OAuth、可恢复传输协议、视频创建以及缩略图更新。未经审核的部分 API 项目的上传会被限制为私密。频道的缩略图权限和接口配额也会影响结果。[桌面 OAuth](https://developers.google.com/identity/protocols/oauth2/native-app) · [视频创建](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert) · [传输协议](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol) · [缩略图](https://developers.google.com/youtube/data/reference/rest/v3/thumbnails/set) | 配好客户端后优先走 API，默认私密，留存视频 ID。另有 Studio 手动入口。 |
| TikTok | Content Posting API 分 Direct Post 和上传到 TikTok 后继续编辑两条路线。Direct Post 有审批、授权、创作者选项和产品用途要求，官方指引对仅供团队自用的上传工具有明确限制。[产品说明](https://developers.tiktok.com/products/content-posting-api/) · [内容分享指引](https://developers.tiktok.com/docs/en/content-sharing-guidelines) | 采用 TikTok Studio；未接入 Direct Post。 |
| 抖音 | 官方文档分“上传视频”和“创建视频”，上传接口列有 video.create.bind scope。平台还会检查应用、绑定账号和令牌权限。[上传文档](https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/video-management/douyin/create-video/upload-video) · [创建文档](https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/video-management/douyin/create-video/video-create) | 使用创作者网页。本版没有内置获批应用。 |
| 快手 | 创建视频包括发起上传、传输、发布三个步骤，需要注册应用、用户授权和 user_video_publish 能力。[官方创建视频文档](https://open.kuaishou.com/platformDocs/openAbility/contentManagement/createAVideo.html) | 使用创作者网页。 |
| B站 | 开放平台列出视频稿件发布、删除和查询能力，并说明开发者身份审核与应用创建要求。[官方文档](https://openhome.bilibili.com/doc) · [开发者工具](https://openhome.bilibili.com/tool) | 使用创作中心投稿页。 |
| 小红书 | 分享开放平台列有图文和视频分享能力；公开的分享流程需要按产品场景接入。此次没有核实可供普通桌面应用直接代发笔记的通用接口。[分享开放平台](https://agora.xiaohongshu.com/) · [网页分享](https://agora.xiaohongshu.com/doc/js) | 使用创作服务平台的投稿表单。 |
| 微信视频号 | 可定位到视频号助手网页和独立项目所记录的投稿路径。本次未核实到向普通个人桌面应用开放的通用发视频接口。[视频号助手](https://channels.weixin.qq.com/) · [可复核的网页路径记录](https://github.com/lachlanchen/AutoPublish/blob/main/docs/SHIPINHAO_PUBLISH_WORKFLOW.md) | 导航到视频号助手，由用户扫码、上传和提交。 |

公开资料能确认接口存在或项目有代码。对具体账号的可用性，仍应以用户自己的应用权限、地区、创作后台和试投回执为准。
