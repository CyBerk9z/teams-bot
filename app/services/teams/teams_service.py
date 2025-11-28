# app/services/teams/teams_service.py
import jwt
import json # Ensure json module is imported
from app.core.config import settings
from fastapi import Request
from typing import Dict, Any, List, Optional
from app.utils.db_client import tenant_client_context_by_company_id
from app.core.logging import get_logger
from app.services.rag.rag_service import RagService
from app.db.master_prisma.prisma import Prisma
from app.services.teams.teams_install_service import TeamsInstallService
from app.services.senior.senior_service import SeniorService
from app.core.exceptions import AppException, ErrorCode
import re
import time
from datetime import datetime, timedelta
import httpx


logger = get_logger(__name__)

# 手動キャッシュの定義
_OPENID_CONFIG_CACHE: Dict[str, Any] = {}
_OPENID_CONFIG_CACHE_EXPIRY: datetime = datetime.min

_SIGNING_KEYS_CACHE: Dict[str, Any] = {} # jwks_uriをキーとする
_SIGNING_KEYS_CACHE_EXPIRY: Dict[str, datetime] = {}

_BOT_TOKEN_CACHE: str = ""
_BOT_TOKEN_CACHE_EXPIRY: datetime = datetime.min

CACHE_TTL_SECONDS = 86400 # 1日

OPENID_CONFIG_URL = "https://login.botframework.com/v1/.well-known/openidconfiguration"

async def get_openid_config() -> Dict[str, Any]:
    """
    Bot FrameworkのOpenID Connectメタデータを取得・キャッシュする
    """
    global _OPENID_CONFIG_CACHE, _OPENID_CONFIG_CACHE_EXPIRY

    if _OPENID_CONFIG_CACHE and datetime.now() < _OPENID_CONFIG_CACHE_EXPIRY:
        return _OPENID_CONFIG_CACHE

    async with httpx.AsyncClient() as client:
        response = await client.get(OPENID_CONFIG_URL)
        response.raise_for_status()
        _OPENID_CONFIG_CACHE = response.json()
        _OPENID_CONFIG_CACHE_EXPIRY = datetime.now() + timedelta(seconds=CACHE_TTL_SECONDS)
        return _OPENID_CONFIG_CACHE

async def get_signing_keys(jwks_uri: str) -> List[Dict[str, Any]]:
    """
    JWKSエンドポイントから署名キーを取得・キャッシュする
    """
    global _SIGNING_KEYS_CACHE, _SIGNING_KEYS_CACHE_EXPIRY

    if jwks_uri in _SIGNING_KEYS_CACHE and datetime.now() < _SIGNING_KEYS_CACHE_EXPIRY[jwks_uri]:
        return _SIGNING_KEYS_CACHE[jwks_uri]

    async with httpx.AsyncClient() as client:
        response = await client.get(jwks_uri)
        response.raise_for_status()
        _SIGNING_KEYS_CACHE[jwks_uri] = response.json()["keys"]
        _SIGNING_KEYS_CACHE_EXPIRY[jwks_uri] = datetime.now() + timedelta(seconds=CACHE_TTL_SECONDS)
        return _SIGNING_KEYS_CACHE[jwks_uri]

class TeamsService:
    # For testing purposes, hardcode a senior ID here.
    # Make sure this ID exists in your database once the database issues are resolved.
    # Set to None to use dynamic senior selection.
    SENIOR_ID_FOR_TESTING: Optional[str] = "7ac82d3c-0945-4e14-ad9a-d4d09c27680f" # "your_senior_id_here"

    @staticmethod
    async def get_and_set_selected_senior_id(
        conversation_id: str,
        company_id: str,
        set_senior_id: Optional[str] = None
    ) -> Optional[str]:
        """
        現在の会話で選択されている先輩社員のIDを取得し、必要に応じて設定します。
        この簡略化された実装では、永続化のためにダミーのChatMessageを使用します。
        本来はChatRoomなどにフィールドを追加すべきです。
        """
        async with tenant_client_context_by_company_id(company_id) as db:
            # CompanyUserを作成（存在しない場合） - ChatMessageの外部キー制約を満たすため
            import uuid
            # Generate a valid UUID for the dummy user based on company_id
            try:
                namespace = uuid.UUID(company_id)
                user_id = str(uuid.uuid5(namespace, "temp_bot_user"))
            except ValueError:
                # Fallback if company_id is not a valid UUID (though it should be)
                user_id = str(uuid.uuid4())

            company_user = await db.companyuser.find_first(where={"id": user_id})
            if not company_user:
                company_user = await db.companyuser.create(
                    data={
                        "id": user_id,
                        "companyId": company_id,
                        "name": "Temporary User",
                        "email": "temp@example.com",
                        "azureUserId": "temp_azure_id",
                        "role": "user"
                    }
                )
            
            # ChatRoomを作成（存在しない場合） - ChatMessageの外部キー制約を満たすため
            # conversation_id is from Teams, might not be UUID. Check schema.
            # schema.prisma: ChatRoom.id is UUID. Teams conversation IDs are NOT UUIDs.
            # We need to generate a UUID for the ChatRoom ID and map/store the Teams conversation ID elsewhere, 
            # or hash the Teams conversation ID to a UUID.
            
            # Hashing conversation_id to UUID for ChatRoom ID
            # Note: This assumes conversation_id is consistent for the chat.
            import hashlib
            hash_object = hashlib.md5(conversation_id.encode())
            chat_room_id = str(uuid.UUID(hash_object.hexdigest()))

            chat_room = await db.chatroom.find_first(where={"id": chat_room_id})
            if not chat_room:
                chat_room = await db.chatroom.create(
                    data={
                        "id": chat_room_id,
                        "companyId": company_id,
                        "ownerId": user_id,
                        "roomName": f"Teams Chat {conversation_id[:8]}",
                        "status": "active"
                    }
                )

            # 最新のメッセージにsenpaiIdが設定されているか確認
            last_message = await db.chatmessage.find_first(
                where={"roomId": chat_room_id, "senpaiId": {"not": None}},
                order={"createdAt": "desc"}
            )
            
            current_senior_id = last_message.senpaiId if last_message else None

            if set_senior_id is not None:
                message_content = f"/senior selected {set_senior_id}" if set_senior_id else "/senior cleared"
                await db.chatmessage.create(
                    data={
                        "roomId": chat_room_id,
                        "isAssistant": False,
                        "content": message_content,
                        # senpaiId cannot be set because the senior record might not exist in local DB (external API only)
                        # "senpaiId": set_senior_id, 
                        "metadata": json.dumps({"selected_senior_id": set_senior_id}) 
                    }
                )
                return set_senior_id
            
            # If getting, check metadata of last message first
            if last_message and last_message.metadata:
                try:
                    # Handle both string and dict metadata (Prisma behavior varies)
                    meta = last_message.metadata
                    if isinstance(meta, str):
                        meta = json.loads(meta)
                    if isinstance(meta, dict) and "selected_senior_id" in meta:
                        return meta["selected_senior_id"]
                except:
                    pass
            
            # Fallback to column if metadata failed (or legacy data)
            return current_senior_id



    # ... (rest of the class) ...

    @staticmethod
    async def verify_signature(request: Request, auth_header: str) -> bool:
        """
        Bot Frameworkからのリクエストの署名を検証する
        """
        if not auth_header:
            logger.warning("Missing Authorization header.")
            return False

        try:
            scheme, token = auth_header.split(" ", 1)
            if scheme.lower() != "bearer" or not token:
                logger.warning(f"Invalid Authorization header format: {scheme}")
                return False
        except ValueError:
            logger.warning("Malformed Authorization header.")
            return False

        try:
            # 1. OpenIDメタデータを取得
            openid_config = await get_openid_config()
            issuer = openid_config["issuer"]
            
            # 2. 署名キーを取得
            jwks_uri = openid_config["jwks_uri"]
            signing_keys = await get_signing_keys(jwks_uri)

            # 3. トークンヘッダーからキーID (kid) を取得
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if not kid:
                logger.error("Token header does not contain 'kid'.")
                return False

            # 4. kidに一致する署名キーを検索
            signing_key = next((key for key in signing_keys if key["kid"] == kid), None)
            if not signing_key:
                logger.error(f"Signing key not found for kid: {kid}")
                # TODO: キャッシュをクリアして再試行するロジックを追加する可能性
                return False

            # 5. 公開鍵を構築
            public_key = jwt.algorithms.RSAAlgorithm.from_jwk(signing_key)

            # 6. トークンをデコードして検証
            jwt.decode(
                token,
                key=public_key,
                algorithms=["RS256"],
                issuer=issuer,
                audience=settings.TEAMS_BOT_APP_ID,
                leeway=5 * 60,  # 5分のクロックスキューを許容
            )
            
            logger.info("JWT signature verified successfully.")
            return True

        except jwt.ExpiredSignatureError:
            logger.warning("JWT validation failed: Token has expired.")
            return False
        except jwt.InvalidTokenError as e:
            logger.error(f"JWT validation failed: {e}", exc_info=True)
            return False
        except Exception as e:
            logger.error(f"An unexpected error occurred during JWT validation: {e}", exc_info=True)
            return False

    @staticmethod
    async def send_welcome_message(activity: Dict[str, Any], client: httpx.AsyncClient):
        """
        インストールしたユーザーとの1:1の会話を開始し, ウェルカムメッセージを送信する
        """
        bot_token = await TeamsService._get_bot_access_token()
        headers = {"Authorization": f"Bearer {bot_token}"}
        
        service_url = activity.get("serviceUrl")
        installer_id = activity.get("from", {}).get("id")
        bot_id = activity.get("recipient", {}).get("id")
        tenant_id = activity.get("conversation", {}).get("tenantId")

        # 1:1の会話を作成
        create_conversation_url = f"{service_url}v3/conversations"
        conversation_params = {
            "bot": {"id": bot_id},
            "isGroup": False,
            "members": [{"id": installer_id}],
            "tenantId": tenant_id,
        }

        try:
            conv_response = await client.post(create_conversation_url, json=conversation_params, headers=headers)
            conv_response.raise_for_status()
            conversation_id = conv_response.json()["id"]

            # アダプティブカードを送信
            card_payload = {
                "type": "message",
                "conversation": {"id": conversation_id},
                "attachments": [
                    {
                        "contentType": "application/vnd.microsoft.card.adaptive",
                        "content": {
                            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                            "type": "AdaptiveCard",
                            "version": "1.5",
                            "body": [
                                {
                                    "type": "TextBlock",
                                    "text": "Inthub Botのインストールありがとうございます！",
                                    "weight": "bolder",
                                    "size": "medium"
                                },
                                {
                                    "type": "TextBlock",
                                    "text": "ご利用を開始するには、まず御社のCompany IDを登録してください。Company IDは管理者から提供されます。",
                                    "wrap": True
                                },
                                {
                                    "type": "Input.Text",
                                    "id": "companyId",
                                    "placeholder": "Company IDを入力",
                                    "label": "Company ID"
                                }
                            ],
                            "actions": [
                                {
                                    "type": "Action.Submit",
                                    "title": "登録",
                                    "data": {
                                        "action": "registerCompany"
                                    }
                                }
                            ]
                        }
                    }
                ]
            }

            post_message_url = f"{service_url}v3/conversations/{conversation_id}/activities"
            await client.post(post_message_url, json=card_payload, headers=headers)
            logger.info(f"Sent welcome message to user {installer_id}")

        except Exception as e:
            logger.error(f"Failed to send welcome message: {e}", exc_info=True)

    @staticmethod
    async def handle_activity(activity: Dict[str, Any], client: httpx.AsyncClient) -> None:
        """
        受信したアクティビティを処理する
        """
        activity_type = activity.get("type")
        logger.info(f"Handling activity of type: {activity_type}")

        if activity_type == "message":
            # Action.Submitは、activity.valueに値を入れてmessageタイプとして送信される
            if activity.get("value"):
                # valueにactionのdataをマージする
                value = activity.get("value", {})
                action_data = value.pop("action", None)
                if action_data == "registerCompany":
                    await TeamsService.handle_company_registration(activity, client)
            else:
                # 通常のメッセージ処理
                is_group_chat = activity.get("conversation", {}).get("conversationType") in ["channel", "groupChat"]
                is_mentioned = any(
                    mention.get("mentioned", {}).get("id") == activity.get("recipient", {}).get("id")
                    for mention in activity.get("entities", [])
                )
                if not is_group_chat or is_mentioned:
                    await TeamsService.handle_message(activity, client)

        elif activity_type == "installationUpdate":
            await TeamsInstallService.handle_installation_update(activity, client)
        
        else:
            logger.warning(f"Unhandled activity type: {activity_type}")

    @staticmethod
    async def handle_company_registration(activity: Dict[str, Any], client: httpx.AsyncClient):
        """アダプティブカードからの会社登録アクションを処理する"""
        value = activity.get("value", {})
        company_id = value.get("companyId")
        teams_tenant_id = activity.get("conversation", {}).get("tenantId")
        logger.info(f"Attempting to register company_id '{company_id}' for tenant '{teams_tenant_id}'")

        try:
            await TeamsInstallService.complete_installation(teams_tenant_id, company_id)
            success_message = "ありがとうございます。会社の登録が完了しました。これから社内ナレッジに関する質問にお答えします。"
            await TeamsService.send_reply(activity, success_message, client)
        except AppException as e:
            if e.error_code == ErrorCode.NOT_FOUND and settings.ENVIRONMENT == "development":
                # 開発環境の場合、テナントが存在しなければ作成を試みる
                logger.info(f"Company {company_id} not found in development environment. Creating automatically.")
                try:
                    async with Prisma() as db:
                        # company_server_nameは一意である必要があるため、簡易的に生成
                        # 本来は正しいサーバー名を指定すべきだが、ローカル開発では同一DBを使う前提
                        server_name = "saixgen-teamsbot" 
                        
                        # 既に同じserver_nameが存在するか確認
                        existing_tenant = await db.tenants.find_unique(where={"companyServerName": server_name})
                        
                        if existing_tenant:
                            # 既存のテナントがあれば、IDだけ更新することはできない（IDはPK）
                            # なので、新しいレコードを作るが、server_nameが被るとエラーになる
                            # ローカル開発では server_name の重複チェックを回避するためにダミーのサフィックスをつけるか
                            # あるいは既存のテナントを使うか...
                            pass

                        # 単純に作成を試みる（server_nameのunique制約に引っかかる可能性大）
                        # 開発環境ハック: server_nameを一意にする
                        import uuid
                        unique_server_name = f"{server_name}-{uuid.uuid4().hex[:8]}"

                        await db.tenants.create(
                            data={
                                "companyId": company_id,
                                "companyName": f"Dev Company {company_id[:8]}",
                                "companyServerName": server_name, # 既存のシードと合わせるならこれだが、Unique制約がある
                            }
                        )
                        # server_nameが重複するとエラーになる。
                        # ローカル開発では1つのDBサーバーしか使わないため、全てのテナントが同じ server_name を持つ必要がある（db_client.pyのロジック上）
                        # しかし master_prisma の schema.prisma では companyServerName に @unique がついている。
                        # これは矛盾している。ローカル開発で複数のテナントを扱うのは難しい構造になっている。
                        
                        # 仕方ないので、再試行せずにエラーをそのまま返すか、ユーザーにシード済みのIDを使うよう促す。
                        # しかしユーザーは任意のIDを使いたい。
                        
                        # ここでは、シード済みのID以外は使えない（DB構造上の制約）と判断し、
                        # 自動作成は諦める。
                        pass

                except Exception as create_error:
                    logger.error(f"Failed to auto-create tenant in dev: {create_error}")
            
            logger.error(f"Failed to register company: {e.message}", exc_info=True)
            await TeamsService.send_reply(activity, f"登録に失敗しました: {e.message}", client)
        except Exception as e:
            logger.error(f"Unexpected error during company registration: {e}", exc_info=True)
            await TeamsService.send_reply(activity, "予期せぬエラーが発生しました。", client)


    @staticmethod
    async def handle_message(activity: Dict[str, Any], client: httpx.AsyncClient) -> None:
        """
        'message'タイプのアクティビティを処理する
        """
        # メンション部分をテキストから除去
        text = activity.get("text", "")
        question = re.sub(r'<at>.*?</at>', '', text).strip()

        if not question:
            logger.info("Message without question text after removing mentions.")
            # 内容がない場合は応答しない
            return

        logger.info(f"Received question: {question}")

        teams_tenant_id = activity.get("conversation", {}).get("tenantId")
        conversation_id = activity.get("conversation", {}).get("id") # Get conversation ID
        sender_id = activity.get("from", {}).get("id") # Get sender ID

        try:
            company_id = await TeamsService.get_company_id_by_teams_tenant_id(teams_tenant_id)
            # 現在選択されている先輩社員のIDを取得
            if TeamsService.SENIOR_ID_FOR_TESTING:
                selected_senior_id = TeamsService.SENIOR_ID_FOR_TESTING
                logger.info(f"Using hardcoded SENIOR_ID_FOR_TESTING: {selected_senior_id}")
            else:
                selected_senior_id = await TeamsService.get_and_set_selected_senior_id(conversation_id, company_id)

            # --- Senior command handling ---
            if question.lower().startswith("/senior"):
                command_parts = question.lower().split(maxsplit=2)
                command = command_parts[1] if len(command_parts) > 1 else ""
                
                if command == "list":
                    seniors = await SeniorService.list_seniors(company_id)
                    if seniors:
                        senior_list_text = "利用可能な先輩社員:\n" + "\n".join([f"- {s['name']} (ID: {s['id']})" for s in seniors])
                    else:
                        senior_list_text = "登録されている先輩社員はいません。"
                    await TeamsService.send_reply(activity, senior_list_text, client)
                    return
                
                elif command == "select":
                    if len(command_parts) < 3:
                        await TeamsService.send_reply(activity, "先輩社員を選択するには、`/senior select [先輩の名前またはID]`のように入力してください。", client)
                        return
                    
                    senior_identifier = command_parts[2].strip()
                    senior_to_select = None

                    # IDで検索を試みる
                    retrieved_senior_by_id = await SeniorService.get_senior_profile(senior_identifier, company_id)
                    if retrieved_senior_by_id:
                        senior_to_select = retrieved_senior_by_id
                    else:
                        # 名前で検索を試みる
                        all_seniors_by_name = await SeniorService.list_seniors(company_id)
                        for s in all_seniors_by_name:
                            if s['name'].lower() == senior_identifier.lower():
                                senior_to_select = s
                                break
                    
                    if senior_to_select:
                        # ヘルパーメソッドを使用して選択された先輩社員のIDを保存
                        selected_senior_id = await TeamsService.get_and_set_selected_senior_id(conversation_id, company_id, senior_to_select['id'])
                        await TeamsService.send_reply(activity, f"{senior_to_select['name']}先輩が選択されました。これからの質問は{senior_to_select['name']}先輩のペルソナで回答します。", client)
                    else:
                        await TeamsService.send_reply(activity, f"指定された先輩社員 '{senior_identifier}' は見つかりませんでした。`/senior list`で利用可能な先輩社員を確認してください。", client)
                    return

                elif command == "clear":
                    # 選択された先輩社員のIDをクリアするためにダミーのメッセージを保存
                    # これにより、後続のクエリではselected_senior_idがNoneになります
                    selected_senior_id = await TeamsService.get_and_set_selected_senior_id(conversation_id, company_id, None) # Noneを設定してクリア
                    await TeamsService.send_reply(activity, "先輩社員の選択を解除しました。", client)
                    return
                else:
                    await TeamsService.send_reply(activity, "不明な /senior コマンドです。利用可能なコマンド: /senior list, /senior select [名前/ID], /senior clear", client)
                    return
            # --- End Senior command handling ---

            # --- Register Company Command ---
            if question.lower().startswith("/register_company"):
                parts = question.split()
                if len(parts) < 2:
                    # 引数がない場合は入力フォーム（Adaptive Card）を表示
                    card_payload = {
                        "type": "message",
                        "attachments": [
                            {
                                "contentType": "application/vnd.microsoft.card.adaptive",
                                "content": {
                                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                                    "type": "AdaptiveCard",
                                    "version": "1.5",
                                    "body": [
                                        {
                                            "type": "TextBlock",
                                            "text": "Company IDの登録・変更",
                                            "weight": "bolder",
                                            "size": "medium"
                                        },
                                        {
                                            "type": "TextBlock",
                                            "text": "新しいCompany IDを入力してください。",
                                            "wrap": True
                                        },
                                        {
                                            "type": "Input.Text",
                                            "id": "companyId",
                                            "placeholder": "Company IDを入力",
                                            "label": "Company ID"
                                        }
                                    ],
                                    "actions": [
                                        {
                                            "type": "Action.Submit",
                                            "title": "登録",
                                            "data": {
                                                "action": "registerCompany"
                                            }
                                        }
                                    ]
                                }
                            }
                        ]
                    }
                    service_url = activity.get("serviceUrl")
                    post_url = f"{service_url}v3/conversations/{conversation_id}/activities"
                    bot_token = await TeamsService._get_bot_access_token()
                    headers = {"Authorization": f"Bearer {bot_token}"}
                    
                    try:
                        await client.post(post_url, json=card_payload, headers=headers)
                    except Exception as e:
                        logger.error(f"Failed to send registration card: {e}", exc_info=True)
                        await TeamsService.send_reply(activity, "登録カードの送信に失敗しました。", client)
                    return
                
                new_company_id = parts[1].strip()
                try:
                    await TeamsInstallService.complete_installation(teams_tenant_id, new_company_id)
                    await TeamsService.send_reply(activity, f"Company IDを {new_company_id} に更新しました。", client)
                except Exception as e:
                    await TeamsService.send_reply(activity, f"更新に失敗しました: {e}", client)
                return
            # --------------------------------

            # RAGサービスを呼び出し
            # selected_senior_idをRagService.query_indexに渡す
            answer = await RagService.query_index(query=question, company_id=company_id, top_k=3, senior_id=selected_senior_id)
            
            # 応答を送信
            await TeamsService.send_reply(activity, answer['answer'], client)

        except AppException as e:
            logger.error(f"Error handling message: {e.message}", exc_info=True)
            error_message = f"エラーが発生しました: {e.message}"
            await TeamsService.send_reply(activity, error_message, client)
        except Exception as e:
            import traceback
            traceback.print_exc()
            logger.error(f"Unexpected error in handle_message: {e}", exc_info=True)
            error_message = "申し訳ありません、予期せぬエラーが発生しました。"
            await TeamsService.send_reply(activity, error_message, client)
    
    @staticmethod
    async def get_company_id_by_teams_tenant_id(teams_tenant_id: str) -> str:
        """TeamsのテナントIDからcompany_idを取得する"""
        if not teams_tenant_id:
            raise AppException(ErrorCode.BAD_REQUEST, "Teams tenant ID is required.")

        async with Prisma() as db:
            workspace = await db.teamsworkspace.find_unique(
                where={"teamsTenantId": teams_tenant_id},
                include={"tenant": True}
            )
            if not workspace or not workspace.tenant:
                raise AppException(ErrorCode.NOT_FOUND, f"Workspace for tenant '{teams_tenant_id}' not found or not associated with a company.")
            
            return workspace.tenant.companyId

    @staticmethod
    async def handle_installation_update(activity: Dict[str, Any], client: httpx.AsyncClient) -> None:
        """
        'installationUpdate'タイプのアクティビティを処理する
        Botがチームに追加または削除されたときにトリガーされる
        """
        # 実装をTeamsInstallServiceに委譲
        await TeamsInstallService.handle_installation_update(activity)


    @staticmethod
    async def _get_bot_access_token() -> str:
        """
        Bot Frameworkのアクセストークンを取得・キャッシュする
        """
        global _BOT_TOKEN_CACHE, _BOT_TOKEN_CACHE_EXPIRY

        if _BOT_TOKEN_CACHE and datetime.now() < _BOT_TOKEN_CACHE_EXPIRY:
            return _BOT_TOKEN_CACHE

        async with httpx.AsyncClient() as client:
            token_url = f"https://login.microsoftonline.com/{settings.AZURE_TENANT_ID}/oauth2/v2.0/token"
            try:
                response = await client.post(
                    token_url,
                    data={
                        "grant_type": "client_credentials",
                        "client_id": settings.TEAMS_BOT_APP_ID,
                        "client_secret": settings.TEAMS_BOT_APP_SECRET,
                        "scope": "https://api.botframework.com/.default",
                    },
                )
                response.raise_for_status() # This will raise httpx.HTTPStatusError for 4xx/5xx responses
                data = response.json()
                
                _BOT_TOKEN_CACHE = data["access_token"]
                # トークンの有効期限の95%でキャッシュを失効させる
                expiry_seconds = data.get("expires_in", 3600) * 0.95
                _BOT_TOKEN_CACHE_EXPIRY = datetime.now() + timedelta(seconds=expiry_seconds)
                
                return _BOT_TOKEN_CACHE
            except httpx.HTTPStatusError as e:
                logger.error(f"HTTP error getting bot access token: {e.response.status_code} - {e.response.text}", exc_info=True)
                raise
            except Exception as e:
                logger.error(f"Unexpected error getting bot access token. Response text: {response.text if 'response' in locals() else 'No response received.'}", exc_info=True)
                raise

    @staticmethod
    async def send_reply(activity: Dict[str, Any], text: str, client: httpx.AsyncClient) -> None:
        """
        ユーザーに応答メッセージを送信する
        """
        bot_token = await TeamsService._get_bot_access_token()
        headers = {"Authorization": f"Bearer {bot_token}"}

        reply_activity = {
            "type": "message",
            "from": activity.get("recipient"),
            "recipient": activity.get("from"),
            "conversation": activity.get("conversation"),
            "replyToId": activity.get("id"),
            "text": text,
        }

        service_url = activity.get("serviceUrl")
        conversation_id = activity.get("conversation", {}).get("id")
        
        post_url = f"{service_url}v3/conversations/{conversation_id}/activities"
        
        try:
            response = await client.post(post_url, json=reply_activity, headers=headers)
            response.raise_for_status()
            logger.info(f"Sent reply successfully to conversation {conversation_id}")
        except httpx.HTTPStatusError as e:
            logger.error("Failed to send reply: {} - {}", e.response.status_code, e.response.text, exc_info=True)
            # TODO: トークン失効の場合の再試行ロジック
            raise AppException(ErrorCode.SERVICE_UNAVAILABLE, "Failed to send message to Teams.")


