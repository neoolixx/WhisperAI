import os

import win32cred
import pywintypes

from .config import Problem

VARIABLES = {"OpenAI": ("OPENAI_API_KEY",), "Gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY")}


def environment(provider):
    return next((v for n in VARIABLES.get(provider, ()) if (v := os.getenv(n, "").strip())), "")


def saved(provider):
    if provider not in VARIABLES:
        return ""
    try:
        item = win32cred.CredRead(f"WhisperAI/{provider}", win32cred.CRED_TYPE_GENERIC, 0)
        return item["CredentialBlob"].decode("utf-16-le")
    except pywintypes.error as e:
        if e.winerror == 1168:
            return ""
        raise Problem("Windows could not read this saved key.") from None
    except UnicodeError:
        raise Problem("Replace the unreadable key in Settings.") from None


def resolve(provider, drafts=None):
    if provider not in VARIABLES:
        return ""
    if drafts is not None and provider in drafts:
        return drafts[provider] or environment(provider)
    return saved(provider) or environment(provider)


def store(provider, value):
    if provider not in VARIABLES:
        return
    target = f"WhisperAI/{provider}"
    try:
        if value:
            win32cred.CredWrite({
                "Type": win32cred.CRED_TYPE_GENERIC, "TargetName": target,
                "CredentialBlob": value, "UserName": "WhisperAI",
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            }, 0)
        else:
            try:
                win32cred.CredDelete(target, win32cred.CRED_TYPE_GENERIC, 0)
            except pywintypes.error as e:
                if e.winerror != 1168:
                    raise
    except (pywintypes.error, ValueError, TypeError):
        raise Problem("Windows could not update Credential Manager.") from None
