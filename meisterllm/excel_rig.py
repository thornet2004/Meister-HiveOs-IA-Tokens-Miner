"""Análise de folhas de Excel na rig, com a SheetBrain incorporada (sheetbrain/).

Recebe os bytes de um .xlsx/.xlsm + a pergunta, corre a SheetBrain (Entender→Executar→
Validar) contra um modelo local da rig (``base_url`` de um llama-server), e devolve a
resposta. Só biblioteca-padrão + o openpyxl incorporado; nada de pip.
"""
import contextlib
import io
import os
import shutil
import tempfile


def analisar(xlsx_bytes, pergunta, model_name, base_url, api_key=""):
    """Devolve sempre um dict (nunca levanta): ok + resposta/erro.

    ``api_key`` é a chave interna do llama-server local (o porteiro lança-o com --api-key).
    """
    pergunta = (pergunta or "").strip()
    if not pergunta:
        return {"ok": False, "erro": "Falta a pergunta sobre a folha."}
    if not xlsx_bytes or xlsx_bytes[:2] != b"PK":  # .xlsx/.xlsm são arquivos ZIP
        return {"ok": False, "erro": "O ficheiro não parece uma folha .xlsx/.xlsm."}

    work = tempfile.mkdtemp(prefix="meister-excel-")
    path = os.path.join(work, "folha.xlsx")
    buf = io.StringIO()
    try:
        with open(path, "wb") as handle:
            handle.write(xlsx_bytes)
        # A SheetBrain escreve registo com emojis no stdout; a rig pode não ter consola.
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            import sheetbrain
            cfg = sheetbrain.Config(
                api_key=api_key or "sk-local", base_url=base_url, deployment=model_name,
                max_turns=2, enable_validation=True, enable_understanding=True,
                total_token_budget=6000, timeout=900,
            )
            agent = sheetbrain.SheetBrain(path, config=cfg, total_token_budget=6000)
            result = agent.run(pergunta, max_turns=2, enable_validation=True, enable_understanding=True)
    except Exception as exc:  # noqa: BLE001 — devolve o erro ao chamador, nunca rebenta o porteiro
        return {"ok": False, "erro": "Falha na análise: " + str(exc)}
    finally:
        shutil.rmtree(work, ignore_errors=True)

    return {
        "ok": bool(result.get("success")),
        "resposta": result.get("answer", ""),
        "confianca": round(float(result.get("confidence_score", 0.0) or 0.0), 2),
        "validado": bool(result.get("validation_passed")),
        "iteracoes": int(result.get("total_iterations", 0) or 0),
        "segundos": round(float(result.get("total_duration", 0.0) or 0.0), 1),
    }
