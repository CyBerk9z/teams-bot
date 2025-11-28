# app/models/teams/model.py
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

class ChannelAccount(BaseModel):
    """
    ユーザーやBotのアカウント情報を表すモデル
    https://learn.microsoft.com/ja-jp/azure/bot-service/rest-api/bot-framework-rest-connector-api-reference#channel-account
    """
    id: str
    name: Optional[str] = None
    role: Optional[str] = None

class ConversationAccount(BaseModel):
    """
    会話（チャネル、グループチャット、DM）の情報を表すモデル
    https://learn.microsoft.com/ja-jp/azure/bot-service/rest-api/bot-framework-rest-connector-api-reference#conversation-account
    """
    isGroup: Optional[bool] = Field(None, alias="isGroup")
    conversationType: Optional[str] = Field(None, alias="conversationType")
    id: str
    name: Optional[str] = None
    tenantId: Optional[str] = Field(None, alias="tenantId")

class Activity(BaseModel):
    """
    Bot Frameworkから送られてくるアクティビティの基本モデル
    https://learn.microsoft.com/ja-jp/azure/bot-service/rest-api/bot-framework-rest-connector-api-reference#activity-object
    """
    type: str
    id: Optional[str] = None
    timestamp: Optional[str] = None
    serviceUrl: Optional[str] = Field(None, alias="serviceUrl")
    channelId: Optional[str] = Field(None, alias="channelId")
    from_account: Optional[ChannelAccount] = Field(None, alias="from")
    recipient: Optional[ChannelAccount] = None
    conversation: Optional[ConversationAccount] = None
    text: Optional[str] = None
    action: Optional[str] = None
    value: Optional[Dict[str, Any]] = None

    class Config:
        populate_by_name = True # aliasを有効にする
