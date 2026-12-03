# 多团队使用说明

## 概念

| 概念 | 说明 |
|---|---|
| 团队 | 独立的任务库、通报配置、审批人、责任人别名 |
| 群绑定 | 每个企微群归属一个团队；群内指令只操作该团队任务 |
| 默认团队 | `default`，原有任务与配置全部归入此团队 |

## 一、创建团队

后台接口（或前端团队管理）：

```http
POST /api/teams?team=default
Content-Type: application/json

{"code": "jiakuan", "name": "家宽团队", "approver": "张扬"}
```

- `code`：唯一标识，建议英文短名
- `approver`：该团队的完成审批人

## 二、绑定群

```http
GET http://127.0.0.1:8010/api/team-groups
Authorization: Bearer dev-admin-token

PUT http://127.0.0.1:8010/api/team-groups
Authorization: Bearer dev-admin-token
Content-Type: application/json

{"conversation_id": "R:10868021926897065", "team_code": "jiakuan"}
```

一个群只能属于一个团队；群未绑定时消息按默认团队处理。

## 三、后台切换团队

管理台顶部新增团队下拉框，选择后：

- 所有请求自动带 `?team=团队编码`
- 任务列表、统计、通报设置、别名、通报群都按当前团队显示

## 四、各团队独立配置

| 配置 | 位置 |
|---|---|
| 通报时间（日报/提醒/统计） | 通报模板设置页 |
| 通报渠道（飞书/企微） | 同上 |
| 企微通报群 | 同上 |
| 责任人别名 | 同上 |
| 审批人 | 团队管理（Team.approver） |

## 五、指令行为

群里 `@助手 我的任务 / 列表 / 完成 / 同意`：

1. Relay 按群查 `team_bindings` 得到团队编码
2. 命令脚本按团队过滤任务、编号、别名、审批人
3. 未绑定群 → 默认团队

## 六、任务编号

每个团队独立编号（1..N），互不干扰。

## 七、数据存储

配置键统一为 `team:{id}:{key}`，默认团队兼容读取旧键（无前缀），便于回滚。

## 八、回滚

升级前快照见 `D:\backup\multi-team-pre-20261203\ROLLBACK.md`。