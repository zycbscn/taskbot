# 微信群消息桥接使用说明

## 概述

本模块实现了任务机器人与微信群的消息桥接功能，通过调用 demand_system 的 API 将任务通报、提醒、统计报表等消息转发到指定的微信群。

## 架构

```
任务机器人 (a6ply4jdaf)
    ↓
wechat_bridge.py (调用 demand_system API)
    ↓
demand_system (http://localhost:5000/api/wechat)
    ↓
wechat_sender.py (发送消息到微信群)
    ↓
微信群 (wx_rob 控制)
```

## 前置条件

1. **demand_system 服务运行中**
   - 地址：http://localhost:5000
   - 确保 `/api/wechat` 端点可用

2. **wx_rob 服务运行中**
   - 地址：D:\rwjqr\yaan\wx_rob\海棠听需1.5.exe
   - 确保微信已登录并加入目标群组

3. **微信群配置**
   - 配置文件：D:\rwjqr\yaan\wx_rob\groups.json
   - 包含所有需要接收消息的群组名称

## API 接口

### 1. 获取群组列表

```bash
GET http://localhost:5000/api/wechat/groups
```

响应：
```json
{
  "code": 200,
  "data": {
    "groups": ["群组1", "群组2"],
    "total": 2
  }
}
```

### 2. 发送文本消息

```bash
POST http://localhost:5000/api/wechat/send
Content-Type: application/json

{
  "message": "消息内容",
  "group": "群组名称（可选）"
}
```

响应：
```json
{
  "code": 200,
  "data": {
    "success": true,
    "results": {
      "群组1": true,
      "群组2": true
    },
    "total": 2,
    "sent": 2
  }
}
```

### 3. 发送图片（待实现）

```bash
POST http://localhost:5000/api/wechat/send/image
Content-Type: application/json

{
  "image_url": "图片URL",
  "group": "群组名称（可选）",
  "caption": "图片说明（可选）"
}
```

### 4. 发送文件（待实现）

```bash
POST http://localhost:5000/api/wechat/send/file
Content-Type: application/json

{
  "file_url": "文件URL",
  "filename": "文件名",
  "group": "群组名称（可选）"
}
```

## 自动转发功能

任务机器人会在以下场景自动转发消息到微信群：

1. **每日任务通报** (`push_report`)
   - 转发文本格式的任务通报
   - 包含任务列表和统计信息

2. **逾期任务提醒** (`push_overdue_reminder`)
   - 转发逾期任务提醒
   - 包含逾期任务列表

3. **任务明细导出** (`push_detail`)
   - 转发文本格式的任务明细
   - 包含所有任务的详细信息

4. **统计报表** (`push_statistics`)
   - 转发统计报表通知
   - 提示查看飞书消息

## 手动发送消息

### Python 代码

```python
from wechat_bridge import send_message_to_wechat_group

# 发送到所有群组
result = send_message_to_wechat_group("测试消息")
print(result)

# 发送到指定群组
result = send_message_to_wechat_group("测试消息", group="群组1")
print(result)
```

### curl 命令

```bash
# 发送到所有群组
curl -X POST http://localhost:5000/api/wechat/send \
  -H "Content-Type: application/json" \
  -d '{"message": "测试消息"}'

# 发送到指定群组
curl -X POST http://localhost:5000/api/wechat/send \
  -H "Content-Type: application/json" \
  -d '{"message": "测试消息", "group": "群组1"}'
```

## 故障排查

### 1. 消息未发送

**检查步骤：**
1. 确认 demand_system 服务运行中：`curl http://localhost:5000/`
2. 确认 wx_rob 服务运行中
3. 查看日志：`D:\rwjqr\yaan\wx_rob\wx4py.log`
4. 检查群组配置：`D:\rwjqr\yaan\wx_rob\groups.json`

### 2. API 调用失败

**常见错误：**
- `Connection refused`: demand_system 服务未启动
- `Timeout`: 网络问题或服务响应慢
- `404 Not Found`: API 端点不存在

**解决方法：**
1. 启动 demand_system：`cd D:\rwjqr\yaan\demand_system && python app.py`
2. 检查防火墙设置
3. 确认 API 端点正确

### 3. 微信群未收到消息

**检查步骤：**
1. 确认微信已登录
2. 确认已加入目标群组
3. 检查群组名称是否匹配（区分大小写）
4. 查看 wx_rob 日志

## 注意事项

1. **消息频率限制**
   - 避免频繁发送消息
   - 建议间隔 1-2 秒

2. **消息长度限制**
   - 单条消息建议不超过 2000 字符
   - 超长消息可能被截断

3. **图片/文件发送**
   - 当前版本仅支持文本消息
   - 图片/文件发送功能待实现

4. **群组配置**
   - 群组名称必须完全匹配
   - 区分大小写

## 日志查看

### 任务机器人日志
```bash
Get-Content C:\Users\zycbs\Documents\Zhanlu\2026-08-28\a6ply4jdaf\service\logs\TaskBotService_*.log -Tail 50
```

### demand_system 日志
```bash
Get-Content D:\rwjqr\yaan\demand_system\logs\*.log -Tail 50
```

### wx_rob 日志
```bash
Get-Content D:\rwjqr\yaan\wx_rob\wx4py.log -Tail 50
```

## 后续优化

1. **图片发送功能**
   - 实现图片上传和发送
   - 支持图片说明

2. **文件发送功能**
   - 实现文件上传和发送
   - 支持 Excel、PDF 等格式

3. **消息队列**
   - 使用 Redis 或 RabbitMQ
   - 提高消息发送可靠性

4. **错误重试**
   - 实现自动重试机制
   - 记录失败消息

## 联系方式

如有问题，请查看项目文档或联系开发者。
