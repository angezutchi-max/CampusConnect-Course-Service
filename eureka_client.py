"""
Helper d'enregistrement auprès d'Eureka Discovery Server (Port 8761).
Microservice CampusConnect - Service des cours (course-service).
"""

import os
import atexit
import logging
import threading

import requests

logger = logging.getLogger(__name__)

EUREKA_SERVER = os.environ.get(
    'EUREKA_SERVER_URL',
    'http://192.168.253.183:8761/eureka/',
)
APP_NAME = "COURSE-SERVICE"
INSTANCE_PORT = int(os.environ.get('COURSE_SERVICE_PORT', 8000))
INSTANCE_IP = os.environ.get('COURSE_SERVICE_IP', '192.168.253.186')
INSTANCE_ID = f"{INSTANCE_IP}:{APP_NAME}:{INSTANCE_PORT}"
RENEWAL_INTERVAL = int(os.environ.get('COURSE_EUREKA_RENEWAL_INTERVAL', 30))
REQUEST_TIMEOUT = 3.0
_stop_event = threading.Event()
_registration_thread = None


def _registration_url():
    return f"{EUREKA_SERVER.rstrip('/')}/apps/{APP_NAME}"


def _instance_url():
    return f"{_registration_url()}/{INSTANCE_ID}"


def register_with_eureka():
    """
    Enregistre le microservice course-service auprès du serveur Eureka via REST.
    """
    instance_data = {
        "instance": {
            "instanceId": INSTANCE_ID,
            "hostName": INSTANCE_IP,
            "app": APP_NAME,
            "ipAddr": INSTANCE_IP,
            "status": "UP",
            "port": {"$": INSTANCE_PORT, "@enabled": "true"},
            "securePort": {"$": 443, "@enabled": "false"},
            "dataCenterInfo": {
                "@class": "com.netflix.appinfo.InstanceInfo$DefaultDataCenterInfo",
                "name": "MyOwn"
            },
            "homePageUrl": f"http://{INSTANCE_IP}:{INSTANCE_PORT}/",
            "statusPageUrl": f"http://{INSTANCE_IP}:{INSTANCE_PORT}/api/courses/health/",
            "healthCheckUrl": f"http://{INSTANCE_IP}:{INSTANCE_PORT}/api/courses/health/",
            "vipAddress": APP_NAME.lower(),
            "secureVipAddress": APP_NAME.lower(),
        }
    }

    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json"
    }

    try:
        resp = requests.post(
            _registration_url(),
            json=instance_data,
            headers=headers,
            timeout=REQUEST_TIMEOUT,
        )
        if resp.status_code in [200, 204]:
            logger.info(f"✅ Microservice {APP_NAME} enregistré avec succès sur Eureka ({EUREKA_SERVER})")
            return True
        else:
            logger.warning(f"⚠️ Eureka registration response status: {resp.status_code}")
            return False
    except requests.RequestException as e:
        logger.info(f"ℹ️ Serveur Eureka indisponible ({e}). Le microservice fonctionne de manière autonome.")
        return False


def _heartbeat_loop():
    registered = False
    while not _stop_event.is_set():
        if not registered:
            registered = register_with_eureka()
        else:
            try:
                response = requests.put(_instance_url(), timeout=REQUEST_TIMEOUT)
                if response.status_code == 404:
                    registered = False
                elif response.status_code not in (200, 204):
                    logger.warning(
                        "Eureka heartbeat failed with HTTP %s",
                        response.status_code,
                    )
                    registered = False
            except requests.RequestException as exc:
                logger.warning("Eureka heartbeat failed: %s", exc)
                registered = False

        _stop_event.wait(RENEWAL_INTERVAL)


def _deregister():
    _stop_event.set()
    if _registration_thread and _registration_thread.is_alive():
        _registration_thread.join(timeout=REQUEST_TIMEOUT)

    try:
        response = requests.delete(_instance_url(), timeout=REQUEST_TIMEOUT)
        if response.status_code not in (200, 204, 404):
            logger.warning("Eureka deregistration failed with HTTP %s", response.status_code)
    except requests.RequestException as exc:
        logger.info("Could not deregister %s from Eureka: %s", APP_NAME, exc)


def start_eureka_registration():
    global _registration_thread
    if _registration_thread and _registration_thread.is_alive():
        return

    _stop_event.clear()
    _registration_thread = threading.Thread(
        target=_heartbeat_loop,
        name="course-eureka-registration",
        daemon=True,
    )
    _registration_thread.start()
    atexit.register(_deregister)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    register_with_eureka()
