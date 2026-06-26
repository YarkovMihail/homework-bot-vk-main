import logging
import sys
import time
from http import HTTPStatus

import requests
import vk_api
from dotenv import load_dotenv
import os

load_dotenv()


PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
VK_TOKEN = os.getenv('VK_TOKEN')
VK_USER_ID = os.getenv('VK_USER_ID')

RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}


HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.'
}

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(
    logging.Formatter('%(asctime)s [%(levelname)s] %(message)s')
)
logger.addHandler(handler)


def check_tokens():
    """Проверяет доступность необходимых переменных окружения."""
    missing = [
        name for name, val in (
            ('PRACTICUM_TOKEN', PRACTICUM_TOKEN),
            ('VK_TOKEN', VK_TOKEN),
            ('VK_USER_ID', VK_USER_ID),
        )
        if not val
    ]
    if missing:
        logger.critical(
            'Отсутствует обязательная переменная окружения: %s. '
            'Программа принудительно остановлена.',
            ', '.join(f"'{m}'" for m in missing)
        )
        return False
    return True


def send_message(vk, message):
    """Отправляет сообщение пользователю в VK.

    :param vk: Экземпляр VK API.
    :param message: Текст сообщения.
    """
    try:
        vk.messages.send(
            user_id=VK_USER_ID,
            message=message,
            random_id=int(time.time())
        )
        logger.debug('Бот отправил сообщение: "%s"', message)
    except Exception as error:
        logger.error('Сбой при отправке сообщения в VK: %s', error)
        raise


def get_api_answer(timestamp):
    """Делает запрос к API Практикума и возвращает ответ.

    :param timestamp: Временная метка для параметра from_date.
    :return: Ответ API в виде словаря Python.
    """
    params = {'from_date': timestamp}
    try:
        response = requests.get(ENDPOINT, headers=HEADERS, params=params)
    except requests.RequestException as error:
        raise ConnectionError(
            f'Ошибка при запросе к эндпоинту {ENDPOINT}: {error}'
        )

    if response.status_code != HTTPStatus.OK:
        raise ValueError(
            f'Эндпоинт {ENDPOINT} недоступен. '
            f'Код ответа API: {response.status_code}'
        )

    return response.json()


def check_response(response):
    """Проверяет ответ API на соответствие ожидаемой структуре.

    :param response: Ответ API, приведённый к типам данных Python.
    :return: Список домашних работ.
    """
    if not isinstance(response, dict):
        raise TypeError(
            f'Ответ API должен быть словарём, получен: {type(response)}'
        )
    if 'homeworks' not in response:
        raise KeyError('В ответе API отсутствует ключ "homeworks"')
    homeworks = response['homeworks']
    if not isinstance(homeworks, list):
        raise TypeError(
            f'Ключ "homeworks" должен содержать список, '
            f'получен: {type(homeworks)}'
        )
    return homeworks


def parse_status(homework):
    """Извлекает статус домашней работы и формирует сообщение.

    :param homework: Словарь с данными об одной домашней работе.
    :return: Строка с вердиктом для отправки в VK.
    """
    if 'homework_name' not in homework:
        raise KeyError('В ответе API отсутствует ключ "homework_name"')
    if 'status' not in homework:
        raise KeyError('В ответе API отсутствует ключ "status"')

    homework_name = homework['homework_name']
    status = homework['status']

    if status not in HOMEWORK_VERDICTS:
        raise ValueError(
            f'Неожиданный статус домашней работы: "{status}"'
        )

    verdict = HOMEWORK_VERDICTS[status]

    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def main():
    """Основная логика работы бота."""
    if not check_tokens():
        sys.exit(1)

    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()
    timestamp = int(time.time())

    last_error_message = None

    while True:
        try:
            response = get_api_answer(timestamp)
            homeworks = check_response(response)

            if homeworks:
                message = parse_status(homeworks[0])
                send_message(vk, message)
                timestamp = response.get('current_date', timestamp)
            else:
                logger.debug('В ответе отсутствуют новые статусы.')

            last_error_message = None

        except Exception as error:
            message = f'Сбой в работе программы: {error}'
            logger.error(message)
            if message != last_error_message:
                try:
                    send_message(vk, message)
                except Exception:
                    pass
                last_error_message = message

        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    main()
