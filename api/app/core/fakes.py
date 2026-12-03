"""Fakes em memória de Google, Meta, R2 e publisher (`FAKE_PUBLISHERS=1`). Nada sai da máquina.

`errors[nome_do_método]` = lista de exceções lançadas, uma por chamada."""

from pathlib import Path

from app.core.external import ExternalError
from app.core.google import SessionExpired, Tokens, UploadState
from app.core.meta import LongToken


class _Fake:
    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self.calls: list[tuple] = []
        self.errors: dict[str, list[Exception]] = {}

    def _call(self, name: str, *args) -> None:
        self.calls.append((name, *args))
        if self.errors.get(name):
            raise self.errors[name].pop(0)

    def named(self, name: str) -> list[tuple]:
        return [c[1:] for c in self.calls if c[0] == name]


class FakeYouTube(_Fake):
    def reset(self) -> None:
        super().reset()
        self.sessions: dict[str, dict] = {}
        self.videos: dict[str, dict] = {}
        self.thumbnails: dict[str, bytes] = {}
        self.playlists: dict[str, list[str]] = {}
        self.lose_final_response = 0  # aceita o último byte e falha a resposta

    def refresh(self, refresh_token):
        self._call("refresh", refresh_token)
        return Tokens("fake-access", 3600)

    def exchange_code(self, code, redirect_uri, verifier):
        self._call("exchange_code", code)
        return Tokens("fake-access", 3600, "fake-refresh")

    def my_channel(self, access_token):
        self._call("my_channel")
        return "UCfake", "Canal Fake"

    def start_upload(self, access_token, metadata, size, notify):
        self._call("start_upload", metadata, size, notify)
        url = f"fake://upload/{len(self.sessions) + 1}"
        self.sessions[url] = {"metadata": metadata, "data": b"", "size": size, "video": None}
        return url

    def _session(self, url):
        if url not in self.sessions:
            raise SessionExpired("youtube: sessão de upload expirada", 404)
        return self.sessions[url]

    def query_upload(self, access_token, session_url, size):
        self._call("query_upload", session_url)
        s = self._session(session_url)
        return UploadState(offset=len(s["data"]), video=s["video"])

    def upload_chunk(self, access_token, session_url, data, offset, size):
        self._call("upload_chunk", session_url, offset, len(data))
        s = self._session(session_url)
        s["data"] = s["data"][:offset] + data
        if len(s["data"]) < s["size"]:
            return UploadState(offset=len(s["data"]))
        vid = f"vid{len(self.videos) + 1:03d}"
        s["video"] = {"id": vid, "status": dict(s["metadata"]["status"])}
        self.videos[vid] = {**s["video"], "metadata": s["metadata"], "data": s["data"]}
        if self.lose_final_response:
            self.lose_final_response -= 1
            raise ExternalError("youtube: falha de rede (resposta perdida)")
        return UploadState(offset=size, video=s["video"])

    def set_thumbnail(self, access_token, video_id, jpeg):
        self._call("set_thumbnail", video_id, len(jpeg))
        self.thumbnails[video_id] = jpeg

    def add_to_playlist(self, access_token, playlist_id, video_id):
        self._call("add_to_playlist", playlist_id, video_id)
        items = self.playlists.setdefault(playlist_id, [])
        if video_id not in items:
            items.append(video_id)

    def get_video(self, access_token, video_id):
        self._call("get_video", video_id)
        return self.videos.get(video_id)


class FakeInstagram(_Fake):
    def exchange(self, short_token):
        self._call("exchange")
        return LongToken("fake-long-token", 60 * 86400)

    def refresh(self, access_token):
        self._call("refresh")
        return LongToken("fake-refreshed-token", 60 * 86400)

    def me(self, access_token):
        self._call("me")
        return "17840000000000001", "conta_fake"


class FakePublisher(_Fake):
    def reset(self) -> None:
        super().reset()
        self.accounts: dict[str, dict] = {}
        self.posts: dict[str, dict] = {}
        self.pending_results: list[dict] = []
        self.canceled: set[str] = set()
        self.maybe_published: set[str] = set()  # `failed` após `media_publish`: DELETE dá 409 até o ack

    def put_account(self, ig_user_id, token_enc, expires_at):
        self._call("put_account", ig_user_id)
        self.accounts[ig_user_id] = {"token_enc": token_enc, "expires_at": expires_at}

    def create_post(self, post):
        self._call("create_post", post["id"])
        # repetir o id não muda nada; id cancelado (lápide) não reativa
        stored = post if post["id"] in self.canceled else self.posts.setdefault(post["id"], post)
        return {"id": post["id"], "media_urls": [f"https://publisher.fake/m/{k}" for k in stored["r2_keys"]]}

    def delete_post(self, post_id):
        self._call("delete_post", post_id)
        if post_id in self.maybe_published:
            raise ExternalError("publisher: HTTP 409", 409)
        if self.posts.pop(post_id, None) is not None:
            self.canceled.add(post_id)

    def results(self):
        self._call("results")
        return list(self.pending_results[:100])

    def ack(self, ids):
        self._call("ack", ids)
        self.pending_results = [r for r in self.pending_results if r["id"] not in ids]
        self.maybe_published -= set(ids)


class FakeBucket(_Fake):
    def reset(self) -> None:
        super().reset()
        self.objects: dict[str, bytes] = {}

    def upload(self, path: Path, key, content_type):
        self._call("upload", key, content_type)
        self.objects[key] = Path(path).read_bytes()


youtube, instagram, publisher, bucket = FakeYouTube(), FakeInstagram(), FakePublisher(), FakeBucket()


def reset() -> None:
    for f in (youtube, instagram, publisher, bucket):
        f.reset()
