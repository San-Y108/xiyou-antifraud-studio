# 《真假西游记》校园反诈动画工作区

[项目指令](AGENTS.md) · [系列工作流](系列工作流.md) · [人物图与配音试听](xiyou-postproduction/assets/角色库/复用清单.md) · [片头片尾](xiyou-postproduction/01_片头与片尾.md) · [声画验收](xiyou-postproduction/07_人物建档与声画同步.md)

在 JCode 或 Codex 中打开仓库根目录。JCode 的 Gemini 按 [GEMINI.md](GEMINI.md) 构思故事、分镜和审查，Codex 按 [AGENTS.md](AGENTS.md) 与 [制作技能](xiyou-postproduction/SKILL.md) 接收指定定稿、制作和后期。历史选题、造型确认和预算只适用于对应的任务。

## 下次开工

| 任务 | 先打开 | 要点 |
|---|---|---|
| 新故事 | [前期交接](交给Gemini.md) · [前期技能](.jcode/skills/xiyou-preproduction/SKILL.md) | 原著情节推动骗局和破局，核实案例。先交 Markdown |
| 按定稿制作 | [系列工作流](系列工作流.md) · [角色库](xiyou-postproduction/assets/角色库/复用清单.md) | 保留镜号、播放序、台词及反转。先复用形象和定声，只列新增待决项 |
| 改一处 | [局修与复验](xiyou-postproduction/09_并行制片与复验.md) | 由版本和秒数定位，只动相关图层，回看接点 |
| 复用旧角色 | [定声参数](xiyou-postproduction/assets/声线库/已确认.json) · [往集对照](xiyou-postproduction/assets/角色库/往集参考/说明.md) | 按完整角色 ID 和形态选图。对白干声用来对照表演，旧片混音不作新定音 |

## 查图和试听

在根目录运行以下命令。查询和校验只用 Python 3 标准库，无需联网或登录即梦。

```sh
python3 xiyou-postproduction/scripts/cast_reuse.py 猪八戒
python3 xiyou-postproduction/scripts/cast_reuse.py 孙悟空
python3 xiyou-postproduction/scripts/cast_reuse.py --check
```

查询结果中的 `detail` 指向角色页，`example` 指向成片实际使用的 WAV。五集基准有 19 份角色档案、16 条定声、84 段采用干声。悟空用固定混声配方，其余 15 位有定音参考。另有往集角色与群演参考。更新已确认资料后可用 `python3 xiyou-postproduction/scripts/cast_registry.py --no-html` 重建索引，随后再校验。

## 同步范围

- 本仓库公开提供前期及制作技能、脚本、模板、古书翻页素材、音乐、角色库，以及重建档案所需的五集对白表、采用录音、造型和技术核验记录。原机批复只提取[造型确认摘要](xiyou-postproduction/assets/角色库/造型确认摘要.json)。素材按原字节校验。
- 原始剧本、分镜工程、动画净片、整集成片、选声网页、付费台账和本机凭据留在原工作区。详细手册中指向制片管理、历史稿、样片、测试片和选声网页的链接只在原机可用。历史资料中的原机路径仅供追溯。新电脑查图和听声可直接用仓库，返修旧片还需对应版本的本地工程。后续提交前请逐项确认新增素材适合公开，避免上传个人信息、凭据或未公开的工程文件。
- 生成与剪辑环境单独配置，包括即梦 CLI、个人剪辑技能、FFmpeg、Pillow、中文字体和所用语音模型。仓库不包含模型权重或登录状态。新集使用 `剧集/<回目>/前期/<版次>/` 和 `剧集/<回目>/制作/<版次>/` 分开保存定稿与产物。
- 新增剧集文件默认忽略。同步前先检查 `git status --short` 与 `git diff --cached --stat`。涉及角色引用新原件时逐项纳入必要依赖，在干净副本中重新运行校验，避免出现原机能用、换机缺图缺声的情况。
