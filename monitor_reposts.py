import os
import json
import random
import time
import asyncio
from playwright.async_api import async_playwright

TARGET_USER = "yenicruz065"
TARGET_ID = "7471037841566385158"
HISTORIAL = f"historial_{TARGET_ID}.json"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
]

def formatear_item_tiktok(item: dict) -> dict | None:
    if not isinstance(item, dict):
        return None
    vid_id = str(item.get("id", "")).strip()
    if not vid_id:
        return None
    autor_obj = item.get("author")
    autor = autor_obj.get("uniqueId", "desconocido") if isinstance(autor_obj, dict) else str(autor_obj or "desconocido")
    stats = item.get("stats") if isinstance(item.get("stats"), dict) else {}
    return {
        "id": vid_id,
        "autor": autor,
        "descripcion": str(item.get("desc", "")),
        "fecha": item.get("createTime", 0),
        "likes": stats.get("diggCount", 0),
        "url": f"https://tiktok.com@{autor}/video/{vid_id}"
    }

async def ejecutar():
    ant = {}
    if os.path.exists(HISTORIAL):
        try:
            with open(HISTORIAL, "r", encoding="utf-8") as f:
                ant = json.load(f)
        except Exception:
            ant = {}

    reposts_capturados = []
    videos_propios = []
    perfil_actual = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent=random.choice(USER_AGENTS),
            viewport={"width": 1366, "height": 768},
            locale="es-MX"
        )
        page = await context.new_page()

        # Interceptar respuestas JSON internas de TikTok (incluye la pestaña Compartidos/Reposts)
        async def interceptar_respuesta(response):
            url = response.url
            if "/api/repost/item_list" in url and response.status == 200:
                try:
                    data = await response.json()
                    for item in data.get("itemList", []):
                        fmt = formatear_item_tiktok(item)
                        if fmt and fmt["id"] not in {x["id"] for x in reposts_capturados}:
                            reposts_capturados.append(fmt)
                except Exception:
                    pass
            elif "/api/post/item_list" in url and response.status == 200:
                try:
                    data = await response.json()
                    for item in data.get("itemList", []):
                        fmt = formatear_item_tiktok(item)
                        if fmt and fmt["id"] not in {x["id"] for x in videos_propios}:
                            videos_propios.append(fmt)
                except Exception:
                    pass

        page.on("response", interceptar_respuesta)

        print(f"[INFO] Abriendo perfil @{TARGET_USER}...")
        await page.goto(f"https://tiktok.com@{TARGET_USER}", wait_until="domcontentloaded", timeout=45000)
        time.sleep(random.uniform(4.0, 6.5))

        # Extraer perfil y videos iniciales del JSON incrustado en el DOM
        raw_json = await page.evaluate("""() => {
            const el = document.getElementById('__UNIVERSAL_DATA_FOR_REHYDRATION__');
            return el ? el.textContent : null;
        }""")

        if raw_json:
            raw = json.loads(raw_json)
            u_info = raw.get("__DEFAULT_SCOPE__", {}).get("webapp.user-detail", {}).get("userInfo", {})
            u = u_info.get("user", {})
            s = u_info.get("stats", {})
            if u:
                perfil_actual = {
                    "id": str(u.get("id", TARGET_ID)),
                    "username": str(u.get("uniqueId", TARGET_USER)),
                    "nombre": str(u.get("nickname", "")),
                    "bio": str(u.get("signature", "")),
                    "privado": bool(u.get("privateAccount", False)),
                    "avatar": str(u.get("avatarLarger", "")),
                    "seguidores": s.get("followerCount", 0),
                    "seguidos": s.get("followingCount", 0),
                    "likes": s.get("heartCount", 0),
                    "videos": s.get("videoCount", 0)
                }
            for k, v in raw.get("ItemModule", {}).items():
                fmt = formatear_item_tiktok(v)
                if fmt and fmt["id"] not in {x["id"] for x in videos_propios}:
                    videos_propios.append(fmt)

        # Hacer clic en la pestaña "Compartidos" / "Reposts" para disparar la carga
        try:
            pestana_repost = page.locator("p, span, div").filter(has_text="Compartidos").first
            if await pestana_repost.count() > 0:
                await pestana_repost.click(timeout=8000)
                time.sleep(random.uniform(4.5, 7.0))
                # Hacer scroll ligero para asegurar que carguen hasta 15 reposts
                await page.mouse.wheel(0, 1200)
                time.sleep(random.uniform(2.5, 4.0))
        except Exception as e:
            print(f"[WARN] No se pudo hacer clic en Compartidos: {e}")

        await browser.close()

    if not perfil_actual:
        print("[ERR] No se obtuvo el perfil (posible captcha). Historial intacto.")
        return

    videos_propios.sort(key=lambda x: x["fecha"], reverse=True)
    videos_6 = videos_propios[:6] or ant.get("ultimos_videos", [])
    reposts_15 = reposts_capturados[:15] or ant.get("ultimos_reposts", [])

    actual = {
        "ultima_revision": time.strftime("%Y-%m-%d %H:%M:%S"),
        "perfil": perfil_actual,
        "ultimos_videos": videos_6,
        "ultimos_reposts": reposts_15
    }

    print(f"\n--- MONITOR @{perfil_actual['username']} (ID: {perfil_actual['id']}) ---")
    print(f"Fecha: {actual['ultima_revision']} | Videos: {len(videos_6)}/6 | Compartidos: {len(reposts_15)}/15")
    print("-" * 50)

    if not ant:
        print("[NUEVO] Base inicial guardada.")
    else:
        cambios = []
        p_ant = ant.get("perfil") or {}
        for campo in ["username", "nombre", "bio", "avatar", "privado", "seguidores", "seguidos", "likes", "videos"]:
            if p_ant.get(campo) != perfil_actual.get(campo):
                cambios.append(f"[CAMBIO] {campo}: '{p_ant.get(campo)}' -> '{perfil_actual.get(campo)}'")
        v_ids = {x.get("id") for x in (ant.get("ultimos_videos") or [])}
        for v in videos_6:
            if v["id"] not in v_ids:
                cambios.append(f"[VIDEO NUEVO] {v['url']} | '{v['desc'][:40]}'")
        r_ids = {x.get("id") for x in (ant.get("ultimos_reposts") or [])}
        for r in reposts_15:
            if r["id"] not in r_ids:
                cambios.append(f"[COMPARTIDO NUEVO] @{r['autor']}: {r['url']} | '{r['desc'][:40]}'")
        for c in (cambios or ["[OK] Sin cambios detectados."]):
            print(c)
    print("-" * 50)

    tmp = f"{HISTORIAL}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(actual, f, ensure_ascii=False, indent=4)
    os.replace(tmp, HISTORIAL)

if __name__ == "__main__":
    asyncio.run(ejecutar())
