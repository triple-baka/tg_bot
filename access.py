from config import CHANNEL_ID
from database import deactivate_subscription
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


async def revoke_access(bot, user_id, text="❌ Ваша подписка истекла.\n\nЧтобы снова получить доступ, приобретите новую подписку."):
    # 1. Убираем из канала (ошибка не должна мешать остальному)
    try:
        await bot.ban_chat_member(CHANNEL_ID, user_id)
        await bot.unban_chat_member(CHANNEL_ID, user_id)
    except Exception as e:
        print("Kick error:", user_id, e)

    # 2. Статус в базе меняем ВСЕГДА, до отправки сообщения
    deactivate_subscription(user_id)

    # 3. Уведомление: если пользователь заблокировал бота, это не страшно
    try:
        await bot.send_message(
            user_id,
            text,
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("⭐ Купить подписку", callback_data="buy_subscription")
            ]]),
        )
    except Exception as e:
        print("Notify error:", user_id, e)