# 🌱 Smart Plant Monitor — Backend Server

## Overview
A lightweight **FastAPI** relay server that bridges three systems:

| System | Protocol | Direction |
|--------|----------|-----------|
| **Telegram** | HTTPS Webhook | Inbound (receives commands) |
| **ESP32** | WebSocket (persistent) | Bidirectional |
| **Hugging Face** | HTTPS POST (fire & forget) | Outbound |

This server does **no heavy computation**. It's a traffic cop
that routes messages between Telegram, the ESP32, and Hugging Face.

---

## Architecture
