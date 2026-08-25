import os
import re
import time
from selenium.common.exceptions import NoAlertPresentException
from pathlib import Path

import requests
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.edge.service import Service as EdgeService
from selenium.webdriver.edge.options import Options as EdgeOptions

# =========================================================
# CONFIGURAÇÕES BÁSICAS
# =========================================================
# TROQUE SOMENTE AQUI PARA ACESSAR O CURSO ESPECÍFICO 👇
CURSO_URL = "https://www.estrategiaconcursos.com.br/app/dashboard/cursos/387737/aulas"
# ex.: "https://www.estrategiaconcursos.com.br/app/dashboard/cursos/22XXXX/aulas"

LOGIN_URL = "https://www.estrategiaconcursos.com.br/app/dashboard/cursos"

# lê login e senha do ambiente
ESTRATEGIA_EMAIL = os.getenv("ESTRATEGIA_EMAIL")
ESTRATEGIA_PASSWORD = os.getenv("ESTRATEGIA_PASSWORD")
if not ESTRATEGIA_EMAIL or not ESTRATEGIA_PASSWORD:
    raise RuntimeError("Defina ESTRATEGIA_EMAIL e ESTRATEGIA_PASSWORD no ambiente antes de rodar.")

# pasta onde vão ficar os vídeos
DOWNLOAD_DIR = Path(os.getenv("DOWNLOAD_DIR", r"C:\estrategia\downloads")).resolve()
DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

# caminho do driver (ajusta se o teu estiver em outro lugar)
EDGE_DRIVER_PATH = os.getenv("ESTRATEGIA_EDGE_DRIVER", r"C:\estrategia\driver\msedgedriver.exe")


def safe_filename(name: str) -> str:
    invalid = '<>:"/\\|?*'
    for ch in invalid:
        name = name.replace(ch, " ")
    name = " ".join(name.split())
    if len(name) > 140:
        name = name[:140]
    return name.strip()


def parse_num_aula(texto: str) -> int:
    if not texto:
        return 9999
    m = re.search(r"[Aa]ula\s+(\d+)", texto)
    if m:
        return int(m.group(1))
    m = re.match(r"\s*(\d+)", texto)
    if m:
        return int(m.group(1))
    return 9999


def create_edge_driver(download_path: Path):
    opts = EdgeOptions()
    opts.add_argument("--start-maximized")

    prefs = {
        "download.default_directory": str(download_path),
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safebrowsing.enabled": True,
    }
    opts.add_experimental_option("prefs", prefs)

    service = EdgeService(executable_path=EDGE_DRIVER_PATH)
    driver = webdriver.Edge(service=service, options=opts)
    return driver


def do_login(driver):
    driver.get(LOGIN_URL)
    time.sleep(3)

    wait = WebDriverWait(driver, 20)
    try:
        email_el = wait.until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "input[type='email'], input[name='email']")
            )
        )
    except Exception:
        return

    email_el.clear()
    email_el.send_keys(ESTRATEGIA_EMAIL)

    pwd_el = driver.find_element(By.CSS_SELECTOR, "input[type='password'], input[name='password']")
    pwd_el.clear()
    pwd_el.send_keys(ESTRATEGIA_PASSWORD)

    print("\n➡️ Faça o login no navegador (se pedir 2FA/captcha).")
    input("Quando o painel carregar seus cursos, aperte ENTER aqui... ")


def listar_aulas(driver):
    driver.get(CURSO_URL)
    time.sleep(5)

    try:
        alert = driver.switch_to.alert
        print("Alerta encontrado:", alert.text)
        alert.accept()      # ou alert.dismiss()
        time.sleep(2)
    except NoAlertPresentException:
        pass

    itens = driver.find_elements(By.XPATH, "//a[contains(@href,'/aulas/')]")

    aulas = []
    vistos = set()

    for el in itens:
        txt = (el.text or "").strip()
        href = el.get_attribute("href") or ""
        if "/aulas/" not in href:
            continue
        if href in vistos:
            continue
        vistos.add(href)

        num = parse_num_aula(txt)
        aulas.append(
            {
                "num": num,
                "nome": txt if txt else f"Aula {str(num).zfill(2)}",
                "href": href,
            }
        )

    aulas.sort(key=lambda x: x["num"])

    print(f"📚 Total de aulas identificadas: {len(aulas)}")
    for a in aulas:
        print(f"   • Aula {a['num']:02d}: {a['nome']}")
    return aulas


def expandir_opcoes_download(driver):
    headers = driver.find_elements(
        By.XPATH,
        "//strong[normalize-space()='Opções de download' or contains(normalize-space(.),'Opções de download')]"
    )

    if not headers:
        return False

    header = headers[0]

    container = header
    try:
        container = header.find_element(By.XPATH, "./ancestor::div[1]")
        container = container.find_element(By.XPATH, "./ancestor::div[1]")
    except Exception:
        pass

    driver.execute_script(
        "arguments[0].scrollIntoView({block:'center'});",
        container
    )

    time.sleep(0.25)

    try:
        container.click()
    except Exception:
        driver.execute_script("arguments[0].click();", container)

    time.sleep(0.35)
    return True


def coletar_links_da_aula_atual(driver, aula_num: int, aula_nome: str):
    resultados = []
    wait = WebDriverWait(driver, 15)

    try:
        wait.until(
            EC.presence_of_element_located(
                (By.CSS_SELECTOR, "a.VideoItem")
            )
        )
    except Exception:
        print("   ⚠️ Não encontrei lista de vídeos nessa aula, pode ser aula só com PDF.")
        return resultados

    videos = driver.find_elements(By.CSS_SELECTOR, "a.VideoItem")
    total = len(videos)

    print(f"   🔎 Vídeos encontrados: {total}")

    nomes_usados_nesta_aula = {}

    for idx in range(total):
        try:
            videos = driver.find_elements(By.CSS_SELECTOR, "a.VideoItem")

            if idx >= len(videos):
                break

            vid_el = videos[idx]

            titulo_video = (
                vid_el.text.replace("\n", " - ")
                if vid_el.text
                else f"video_{idx + 1}"
            ).strip()

            driver.execute_script(
                "arguments[0].scrollIntoView({block:'center'});",
                vid_el
            )

            time.sleep(0.15)

            try:
                clickable = vid_el.find_element(
                    By.XPATH,
                    "ancestor::a[1]"
                )
            except Exception:
                try:
                    clickable = vid_el.find_element(
                        By.XPATH,
                        "ancestor::button[1]"
                    )
                except Exception:
                    clickable = vid_el

            try:
                clickable.click()
            except Exception:
                driver.execute_script(
                    "arguments[0].click();",
                    clickable
                )

            time.sleep(0.9)

            ok = expandir_opcoes_download(driver)

            if not ok:
                print(
                    f"      ⚠️ Vídeo {idx + 1:02d}: "
                    "não consegui abrir 'Opções de download'"
                )
                continue

            botoes_480 = driver.find_elements(
                By.XPATH,
                "//a[contains(@class,'Button')]"
                "[contains(translate(normalize-space(.),'p','P'),'480P')]"
            )

            if not botoes_480:
                botoes_480 = driver.find_elements(
                    By.XPATH,
                    "//*[strong[contains(.,'Opções de download')]]"
                    "//following::a[contains(@class,'Button')]"
                    "[contains(translate(normalize-space(.),'p','P'),'480P')]"
                )

            if not botoes_480:
                print(
                    f"      ⚠️ Vídeo {idx + 1:02d}: "
                    "botão 480p não apareceu"
                )
                continue

            href = botoes_480[0].get_attribute("href")

            if not href:
                print(
                    f"      ⚠️ Vídeo {idx + 1:02d}: "
                    "botão 480p sem href"
                )
                continue

            base_title = safe_filename(titulo_video)

            if base_title in nomes_usados_nesta_aula:
                c = nomes_usados_nesta_aula[base_title] + 1
                nomes_usados_nesta_aula[base_title] = c
                base_title = f"{base_title} ({c})"
            else:
                nomes_usados_nesta_aula[base_title] = 1

            print(
                f"      ✅ Vídeo {idx + 1:02d}: "
                f"{base_title} -> {href}"
            )

            resultados.append(
                {
                    "aula_num": aula_num,
                    "aula_nome": safe_filename(aula_nome),
                    "video_num": idx + 1,
                    "video_titulo": base_title,
                    "url": href,
                }
            )

        except Exception as e:
            print(f"      ❌ Erro no vídeo {idx + 1:02d}: {e}")

    return resultados


def baixar_links(itens, download_dir: Path, max_tentativas=3):
    if not itens:
        print("⚠️ Nenhum link para baixar.")
        return

    nomes_globais = {}
    print(f"\n⬇️ Iniciando downloads ({len(itens)} arquivos)...\n")

    for i, item in enumerate(itens, start=1):
        aula_num = item["aula_num"]
        video_num = item["video_num"]
        titulo = item["video_titulo"]
        url = item["url"]

        aula_str = f"Aula {aula_num:02d}"
        video_str = f"Vídeo {video_num:02d}"

        base_name = f"{aula_str} - {video_str} - {titulo}"
        base_name = safe_filename(base_name)

        if base_name in nomes_globais:
            c = nomes_globais[base_name] + 1
            nomes_globais[base_name] = c
            final_name = f"{base_name} ({c}).mp4"
        else:
            nomes_globais[base_name] = 1
            final_name = f"{base_name}.mp4"

        destino = download_dir / final_name

        if destino.exists() and destino.stat().st_size > 0:
            print(f"   ⏭️ {final_name} já existe, pulando.")
            continue

        tent = 1
        sucesso = False
        while tent <= max_tentativas and not sucesso:
            print(f"➡️ {i}/{len(itens)} - baixando {final_name} (tentativa {tent}/{max_tentativas})...")
            try:
                with requests.get(url, stream=True, timeout=120) as r:
                    r.raise_for_status()
                    with open(destino, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 512):
                            if chunk:
                                f.write(chunk)
                print(f"   ✅ salvo em {destino}")
                sucesso = True
            except Exception as e:
                print(f"   ❌ erro ao baixar: {e}")
                tent += 1
                time.sleep(3)

        if not sucesso:
            print(f"   🚩 não consegui baixar {final_name} depois de {max_tentativas} tentativas.")

    print("\n🎉 Downloads concluídos.")


def main():
    driver = create_edge_driver(DOWNLOAD_DIR)
    try:
        do_login(driver)

        aulas = listar_aulas(driver)

        todos_itens = []

        for aula in aulas:
            num = aula["num"]
            nome = aula["nome"]
            href = aula["href"]

            driver.get(href)
            time.sleep(2.2)

            print(f"\n➡️ Abrindo {nome} (Aula {num:02d})")
            itens = coletar_links_da_aula_atual(driver, num, nome)
            todos_itens.extend(itens)

        out_txt = DOWNLOAD_DIR / "links_estrategia_480p.txt"
        linhas = [
            f"{i['aula_num']:02d};{i['video_num']:02d};{i['video_titulo']};{i['url']}"
            for i in todos_itens
        ]
        out_txt.write_text("\n".join(linhas), encoding="utf-8")
        print(f"\n✅ Links salvos em: {out_txt}")

        baixar_links(todos_itens, DOWNLOAD_DIR)

        print("\n✅ Processo completo.")
    finally:
        # se quiser fechar o navegador no final:
        # driver.quit()
        pass


if __name__ == "__main__":
    main()
