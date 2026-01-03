#!/usr/bin/env python3
"""
Lightning ON/OFF Bot
LND 노드 채널 상태 모니터링 및 Discord 알림 봇

GitHub: https://github.com/YOUR_USERNAME/lightning-onoff-bot
License: MIT
"""

__version__ = "1.0.0"
__author__ = "mr.b"

import discord
from discord.ext import commands, tasks
import grpc
import codecs
import json
import os
import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo
import sys
import threading
import logging
from dotenv import load_dotenv
from dataclasses import dataclass
from typing import Optional, Dict, Set, List

# .env 파일 로드
load_dotenv()

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# gRPC proto 파일 경로
PROTO_PATH = os.environ.get('LND_PROTO_PATH', os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROTO_PATH)

try:
    import lightning_pb2 as ln
    import lightning_pb2_grpc as lnrpc
except ImportError:
    logger.error("gRPC proto 파일을 찾을 수 없습니다.")
    logger.error("lightning_pb2.py와 lightning_pb2_grpc.py 파일이 필요합니다.")
    logger.error("README.md의 Proto 파일 생성 방법을 참조하세요.")
    sys.exit(1)


@dataclass
class Config:
    """봇 설정"""
    discord_bot_token: str
    discord_webhook_url: str
    command_prefix: str = "!"
    lnd_grpc_host: str = "127.0.0.1:10009"
    lnd_rest_host: str = "https://127.0.0.1:8080"
    macaroon_path: str = ""
    tls_cert_path: str = ""
    config_file: str = "channels_config.json"
    check_interval_minutes: int = 5
    timezone: str = "Asia/Seoul"
    
    @classmethod
    def from_env(cls) -> 'Config':
        """환경 변수에서 로드"""
        return cls(
            discord_bot_token=os.environ.get('DISCORD_BOT_TOKEN', ''),
            discord_webhook_url=os.environ.get('DISCORD_WEBHOOK_URL', ''),
            command_prefix=os.environ.get('COMMAND_PREFIX', '!'),
            lnd_grpc_host=os.environ.get('LND_GRPC_HOST', '127.0.0.1:10009'),
            lnd_rest_host=os.environ.get('LND_REST_HOST', 'https://127.0.0.1:8080'),
            macaroon_path=os.environ.get('LND_MACAROON_PATH', ''),
            tls_cert_path=os.environ.get('LND_TLS_CERT_PATH', ''),
            config_file=os.environ.get('CONFIG_FILE', 'channels_config.json'),
            check_interval_minutes=int(os.environ.get('CHECK_INTERVAL_MINUTES', '5')),
            timezone=os.environ.get('TIMEZONE', 'Asia/Seoul'),
        )


class LNDClient:
    """LND 노드 클라이언트"""
    
    def __init__(self, config: Config):
        self.config = config
        self.stub: Optional[lnrpc.LightningStub] = None
        self.macaroon: Optional[bytes] = None
        self.rest_macaroon: Optional[str] = None
        self.my_pubkey: Optional[str] = None
        
    def connect(self) -> bool:
        """LND 연결"""
        try:
            with open(self.config.macaroon_path, 'rb') as f:
                macaroon_bytes = f.read()
                self.macaroon = codecs.encode(macaroon_bytes, 'hex')
                self.rest_macaroon = self.macaroon.decode()
            
            with open(self.config.tls_cert_path, 'rb') as f:
                cert = f.read()
            
            creds = grpc.composite_channel_credentials(
                grpc.ssl_channel_credentials(cert),
                grpc.metadata_call_credentials(self._metadata_callback)
            )
            
            channel = grpc.secure_channel(
                self.config.lnd_grpc_host, creds,
                [('grpc.max_receive_message_length', 50*1024*1024),
                 ('grpc.max_send_message_length', 50*1024*1024)]
            )
            self.stub = lnrpc.LightningStub(channel)
            
            info = self.stub.GetInfo(ln.GetInfoRequest())
            self.my_pubkey = info.identity_pubkey
            
            logger.info(f"✅ LND 연결 성공: {self.my_pubkey[:16]}...")
            return True
            
        except Exception as e:
            logger.error(f"❌ LND 연결 실패: {e}")
            return False
    
    def _metadata_callback(self, context, callback):
        callback([('macaroon', self.macaroon)], None)
    
    def get_channels(self) -> List[dict]:
        """REST API로 채널 목록"""
        try:
            import requests
            r = requests.get(
                f"{self.config.lnd_rest_host}/v1/channels",
                headers={'Grpc-Metadata-macaroon': self.rest_macaroon},
                verify=self.config.tls_cert_path, timeout=10
            )
            return r.json().get('channels', []) if r.status_code == 200 else []
        except Exception as e:
            logger.error(f"REST API 실패: {e}")
            return []
    
    def get_network_graph(self):
        return self.stub.DescribeGraph(ln.ChannelGraphRequest())
    
    def subscribe_channel_graph(self):
        return self.stub.SubscribeChannelGraph(ln.GraphTopologySubscription())


class ChannelMonitor:
    """채널 모니터"""
    
    def __init__(self, config: Config, lnd: LNDClient):
        self.config = config
        self.lnd = lnd
        self.channel_config: Dict[str, dict] = {}
        self.channel_state: Dict[str, dict] = {}
        self.tz = ZoneInfo(config.timezone)
        self._load_config()
    
    def _load_config(self):
        if os.path.exists(self.config.config_file):
            try:
                with open(self.config.config_file, 'r', encoding='utf-8') as f:
                    self.channel_config = json.load(f)
            except:
                self.channel_config = {}
    
    def save_config(self):
        with open(self.config.config_file, 'w', encoding='utf-8') as f:
            json.dump(self.channel_config, f, indent=2, ensure_ascii=False)
    
    def get_monitored_pubkeys(self) -> Set[str]:
        return {c.get('pubkey') for c in self.channel_config.values() if isinstance(c, dict)}
    
    def get_channel_info(self, pubkey: str) -> tuple:
        for name, cfg in self.channel_config.items():
            if cfg.get('pubkey') == pubkey:
                return name, cfg.get('user_id', '')
        return None, ''
    
    def load_initial_state(self):
        """초기 상태 로드 (REST 우선)"""
        logger.info("🔍 채널 상태 로딩...")
        monitored = self.get_monitored_pubkeys()
        if not monitored:
            return
        
        rest_pubkeys = set()
        for ch in self.lnd.get_channels():
            pk = ch.get('remote_pubkey', '')
            if pk not in monitored:
                continue
            
            name, user_id = self.get_channel_info(pk)
            if not name:
                continue
            
            cid = ch.get('chan_id', '')
            active = ch.get('active', False)
            
            self.channel_state[cid] = {
                'name': name, 'pubkey': pk, 'disabled': not active,
                'user_id': user_id, 'source': 'REST'
            }
            rest_pubkeys.add(pk)
            logger.info(f"  [REST] {name}: {'🔴 OFF' if not active else '🟢 ON'}")
        
        # Gossip 보완
        try:
            for edge in self.lnd.get_network_graph().edges:
                cid = str(edge.channel_id)
                if cid in self.channel_state:
                    continue
                
                pk = None
                if edge.node1_pub in monitored:
                    pk = edge.node1_pub
                    disabled = edge.node1_policy.disabled if edge.node1_policy else True
                elif edge.node2_pub in monitored:
                    pk = edge.node2_pub
                    disabled = edge.node2_policy.disabled if edge.node2_policy else True
                
                if not pk or pk in rest_pubkeys:
                    continue
                
                name, user_id = self.get_channel_info(pk)
                if name:
                    self.channel_state[cid] = {
                        'name': name, 'pubkey': pk, 'disabled': disabled,
                        'user_id': user_id, 'source': 'Gossip'
                    }
                    logger.info(f"  [Gossip] {name}: {'🔴 OFF' if disabled else '🟢 ON'}")
        except Exception as e:
            logger.error(f"Gossip 실패: {e}")
        
        logger.info(f"✅ {len(self.channel_state)}개 채널 로딩 완료")
    
    def check_changes(self) -> List[dict]:
        """상태 변화 체크"""
        changes = []
        monitored = self.get_monitored_pubkeys()
        
        for ch in self.lnd.get_channels():
            pk = ch.get('remote_pubkey', '')
            if pk not in monitored:
                continue
            
            cid = ch.get('chan_id', '')
            is_off = not ch.get('active', False)
            
            if cid in self.channel_state:
                info = self.channel_state[cid]
                if info['disabled'] != is_off:
                    changes.append({
                        'name': info['name'],
                        'user_id': info['user_id'],
                        'is_off': is_off
                    })
                    info['disabled'] = is_off
        
        return changes
    
    def get_time(self) -> str:
        return datetime.now(self.tz).strftime('%Y-%m-%d %H:%M:%S')


class LightningOnOffBot(commands.Bot):
    """Lightning ON/OFF Bot"""
    
    def __init__(self, config: Config, lnd: LNDClient, monitor: ChannelMonitor):
        intents = discord.Intents.default()
        intents.message_content = True
        super().__init__(command_prefix=config.command_prefix, intents=intents)
        
        self.config = config
        self.lnd = lnd
        self.monitor = monitor
        self.gossip_thread = None
        self._register_commands()
    
    def _register_commands(self):
        @self.command(name="채널추가", aliases=["add"])
        async def add_channel(ctx, name: str, pubkey: str, user: discord.Member = None):
            """노드 모니터링 추가"""
            if len(pubkey) != 66 or not all(c in '0123456789abcdefABCDEF' for c in pubkey):
                return await ctx.send("❌ 잘못된 pubkey (66자리 16진수)")
            
            for n, c in self.monitor.channel_config.items():
                if c.get('pubkey') == pubkey:
                    return await ctx.send(f"❌ 이미 `{n}`로 등록됨")
            
            self.monitor.channel_config[name] = {
                "pubkey": pubkey,
                "user_id": str(user.id if user else ctx.author.id),
                "added_at": datetime.now().isoformat()
            }
            self.monitor.save_config()
            threading.Thread(target=self.monitor.load_initial_state, daemon=True).start()
            
            await ctx.send(embed=discord.Embed(
                title="✅ 추가 완료",
                description=f"**{name}** | `{pubkey[:20]}...`",
                color=discord.Color.green()
            ))
        
        @self.command(name="채널삭제", aliases=["remove", "del"])
        async def remove_channel(ctx, name: str):
            """노드 모니터링 삭제"""
            if name not in self.monitor.channel_config:
                return await ctx.send(f"❌ `{name}` 없음")
            
            del self.monitor.channel_config[name]
            self.monitor.save_config()
            self.monitor.channel_state = {k: v for k, v in self.monitor.channel_state.items() if v['name'] != name}
            
            await ctx.send(embed=discord.Embed(
                title="✅ 삭제 완료", description=f"`{name}`", color=discord.Color.red()
            ))
        
        @self.command(name="채널목록", aliases=["list", "ls"])
        async def list_channels(ctx):
            """등록된 노드 목록"""
            if not self.monitor.channel_config:
                return await ctx.send("📭 등록된 노드 없음")
            
            items = list(self.monitor.channel_config.items())
            for i in range(0, len(items), 20):
                embed = discord.Embed(
                    title=f"📊 노드 목록 ({i//20+1}/{(len(items)-1)//20+1})",
                    description=f"{len(items)}개 노드 | {self.config.check_interval_minutes}분 주기",
                    color=discord.Color.blue()
                )
                for j, (name, cfg) in enumerate(items[i:i+20], i+1):
                    pk = cfg.get('pubkey', '')
                    status = "❓"
                    for info in self.monitor.channel_state.values():
                        if info.get('pubkey') == pk:
                            status = "🔴 OFF" if info['disabled'] else "🟢 ON"
                            break
                    embed.add_field(name=f"{j}. {name} {status}", value=f"`{pk[:16]}...`", inline=False)
                await ctx.send(embed=embed)
        
        @self.command(name="도움말", aliases=["h"])
        async def help_cmd(ctx):
            """도움말"""
            p = self.config.command_prefix
            embed = discord.Embed(title="⚡ Lightning ON/OFF Bot", color=discord.Color.gold())
            embed.add_field(name=f"{p}채널추가 <이름> <pubkey> [@멘션]", value="노드 추가", inline=False)
            embed.add_field(name=f"{p}채널삭제 <이름>", value="노드 삭제", inline=False)
            embed.add_field(name=f"{p}채널목록", value="노드 목록", inline=False)
            embed.set_footer(text=f"v{__version__}")
            await ctx.send(embed=embed)
    
    async def setup_hook(self):
        self.periodic_check.start()
    
    @tasks.loop(minutes=5)
    async def periodic_check(self):
        """주기적 상태 체크"""
        try:
            logger.info("🔄 주기 체크")
            changes = await asyncio.get_event_loop().run_in_executor(None, self.monitor.check_changes)
            for c in changes:
                await self._send_alert(c)
            logger.info(f"✅ 완료 (변경: {len(changes)})")
        except Exception as e:
            logger.error(f"체크 실패: {e}")
    
    @periodic_check.before_loop
    async def before_check(self):
        await self.wait_until_ready()
        self.periodic_check.change_interval(minutes=self.config.check_interval_minutes)
    
    async def _send_alert(self, change: dict):
        """Discord 알림 전송"""
        import aiohttp
        
        is_off = change['is_off']
        payload = {
            "embeds": [{
                "title": f"⚡ {'🔴 채널 OFF' if is_off else '🟢 채널 ON'}",
                "description": f"**채널:** `{change['name']}`\n**시간:** {self.monitor.get_time()}",
                "color": 15158332 if is_off else 3447003
            }]
        }
        if is_off and change['user_id']:
            payload["content"] = f"<@{change['user_id']}>"
        
        try:
            async with aiohttp.ClientSession() as s:
                await s.post(self.config.discord_webhook_url, json=payload)
            logger.info(f"📢 알림: {change['name']} {'OFF' if is_off else 'ON'}")
        except Exception as e:
            logger.error(f"알림 실패: {e}")
    
    def start_gossip(self):
        """Gossip 모니터링 시작"""
        def listen():
            self.monitor.load_initial_state()
            try:
                for upd in self.lnd.subscribe_channel_graph():
                    for cu in upd.channel_updates:
                        cid = str(cu.chan_id)
                        if cid in self.monitor.channel_state:
                            info = self.monitor.channel_state[cid]
                            if info.get('source') == 'REST':
                                continue
                            try:
                                is_off = cu.disabled
                                if info['disabled'] != is_off:
                                    info['disabled'] = is_off
                                    asyncio.run_coroutine_threadsafe(
                                        self._send_alert({'name': info['name'], 'user_id': info['user_id'], 'is_off': is_off}),
                                        self.loop
                                    )
                            except:
                                pass
            except Exception as e:
                logger.error(f"Gossip 실패: {e}")
        
        threading.Thread(target=listen, daemon=True).start()
        logger.info("🎧 Gossip 시작")


def main():
    """메인 함수"""
    config = Config.from_env()
    
    if not config.discord_bot_token or not config.discord_webhook_url:
        logger.error("❌ DISCORD_BOT_TOKEN, DISCORD_WEBHOOK_URL 필요")
        sys.exit(1)
    
    if not config.macaroon_path or not config.tls_cert_path:
        logger.error("❌ LND_MACAROON_PATH, LND_TLS_CERT_PATH 필요")
        sys.exit(1)
    
    lnd = LNDClient(config)
    if not lnd.connect():
        sys.exit(1)
    
    monitor = ChannelMonitor(config, lnd)
    bot = LightningOnOffBot(config, lnd, monitor)
    
    @bot.event
    async def on_ready():
        logger.info("=" * 50)
        logger.info(f"✅ {bot.user} 로그인")
        logger.info(f"📊 {len(monitor.channel_config)}개 노드 모니터링")
        logger.info("=" * 50)
        bot.start_gossip()
    
    logger.info(f"🤖 Lightning ON/OFF Bot v{__version__}")
    bot.run(config.discord_bot_token)


if __name__ == "__main__":
    main()
