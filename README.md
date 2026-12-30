# 《真假西游记》校园反诈动画工作区

[先审逐秒分镜，再让即梦拍连续动作](xiyou-postproduction/08_Codex与即梦职责及验收.md)。剧本、分镜和开拍前图音分别确认。

即梦负责正戏画面，直接拍清表演、动作和屏幕文字。Codex 选完整原段、裁首尾、顺接，负责声音、字幕、片头片尾和验收。画面有误先换同镜合格原段，仍缺再按授权让即梦补拍，不自行贴图改戏。

[项目指令](AGENTS.md) · [系列工作流](系列工作流.md) · [人物图与配音试听](xiyou-postproduction/assets/角色库/复用清单.md) · [片头片尾](xiyou-postproduction/01_片头与片尾.md) · [声画验收](xiyou-postproduction/07_人物建档与声画同步.md)

本仓库提供《真假西游记》的前期、制片、剪辑与角色素材。打开项目根目录，Codex 按 [AGENTS.md](AGENTS.md) 统筹并执行制作，Jcode 从 [GEMINI.md](GEMINI.md) 接收分镜与视频内容语言委托。只需要独立安装的工作流时，可用[西游反诈短剧 Skill](https://github.com/San-Y108/xiyou-antifraud-short-drama-skill)。

## 下次开工

**任何视频生成前都要先给用户看重要帧、人物形象，听实际样音。** 用一份 [Markdown 确认单](xiyou-postproduction/模板/开拍前确认.md)展示本批图音，包含复用项。三项明确确认后才可在授权内试拍、生成正片或补拍。改动只复核受影响项。详见[生效范围](xiyou-postproduction/04_每集技能与生产流程.md#开拍前确认)和[送审文件核对方法](xiyou-postproduction/references/声画复验工具.md#开拍前核对送审材料)。

**人物图和样音逐人对应。** 先按播放序展示重要帧，接着每人一组，姓名和形态下放本人单人图，图下紧跟本人的独立试听、完整声线编号及选用状态，再换下一人。已定角色也这样展示。候选逐条可听，不混播多人，不把所有图和所有声音分成两份。只出声或不发声的角色按实标注。

**系列角色随做随存。** Codex 每次出图就保存原件、来源、形态和版本，样音到手即关联同一身份。候选、历史剧照和正式基准分开。每回先按角色和确切别名查库，跨集沿用已定面貌、服饰特征、体型与音色。新造型或改声须经用户明确确认，保留旧版。 详见[逐人留档与复用](xiyou-postproduction/07_人物建档与声画同步.md#逐人留档与复用)。

- **分镜与视频内容语言**是 [Jcode](.jcode/skills/xiyou-preproduction/SKILL.md) 的全部职责。有定稿就沿用。Gemini 4 Neon [思考档位](xiyou-postproduction/04_每集技能与生产流程.md#jcode-neon-思考档位)最高 High（高深度推理），禁用极限深度。Codex 保持当前模型，负责资料、审查、排期、技术提示词、制作与后期。
- **定稿制作**按[制作技能](xiyou-postproduction/SKILL.md)保留原镜号、播放序、台词及反转，交接材料用 Markdown。确认内容、费用和发布各自核实。
- **剪辑与局修**读[项目剪辑技能](skills/codex-video-edit/SKILL.md)和[返修与连戏](xiyou-postproduction/10_返修与连戏.md)。同角跨集连听，逐句核嘴部开合和字幕换条。核对即梦原片亮屏短字、触点与遮挡，避免运动贴图。按[声线、口型与屏幕复验](xiyou-postproduction/11_声线口型与屏幕复验.md)从导出片检查。

## 查图和试听

在根目录运行以下命令。查询和校验只用 Python 3 标准库，无需联网或登录即梦。

```sh
python3 xiyou-postproduction/scripts/cast_reuse.py 猪八戒
python3 xiyou-postproduction/scripts/cast_reuse.py 孙悟空
python3 xiyou-postproduction/scripts/cast_reuse.py --check
```

查询结果中的 `detail` 指向角色页，`example` 指向成片实际使用的 WAV。公开版保留五集基准的 19 份角色档案、16 条定声和 84 段采用干声。本机后续新增的角色以当前角色库为准。定声已有混声配方或参考录音的，按完整编号复用。另有往集角色与群演参考。更新已确认资料后可用 `python3 xiyou-postproduction/scripts/cast_registry.py --no-html` 重建索引，随后再校验。

## 本地验证

在根目录运行 `python3 -m unittest discover -s xiyou-postproduction/scripts/tests -v`。素材检查需要 Python 3.11 以上和 FFmpeg。测试使用临时副本，不会启动生成、付费或发布。按[复验工具说明](xiyou-postproduction/references/声画复验工具.md)使用当集清单或成片。检查文件一致性后仍需核对用户原话、实际听感和画面。

## 同步范围

- 本仓库公开提供前期及制作技能、脚本、模板、古书翻页素材、音乐、角色库，以及重建档案所需的五集对白表、采用录音、造型和技术核验记录。原机批复只提取[造型确认摘要](xiyou-postproduction/assets/角色库/造型确认摘要.json)。素材按原字节校验。
- 原始剧本、分镜工程、动画净片、整集成片、选声网页、付费台账和本机凭据留在原工作区。详细手册中指向制片管理、历史稿、样片、测试片和选声网页的链接只在原机可用。历史资料中的原机路径仅供追溯。新电脑查图和听声可直接用仓库，返修旧片还需对应版本的本地工程。后续提交前请逐项确认新增素材适合公开，避免上传个人信息、凭据或未公开的工程文件。
- 项目内含西游专用剪辑技能。外部环境包括即梦 CLI、FFmpeg、Pillow、中文字体和所用语音模型。仓库不包含模型权重或登录状态。新集使用 `剧集/<回目>/前期/<版次>/` 和 `剧集/<回目>/制作/<版次>/` 分开保存定稿与产物。
- 同步 Skill 和项目要求时，按路径选取文档、模板、脚本和测试。新角色图片、样音和本机选声记录不随规则更新公开。新增剧集文件默认忽略。同步前先检查 `git status --short` 与 `git diff --cached --stat`。涉及角色引用新原件时逐项纳入必要依赖，在干净副本中重新运行校验，避免出现原机能用、换机缺图缺声的情况。
