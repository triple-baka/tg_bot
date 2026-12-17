import asyncio
from datetime import datetime

import stripe
from access import revoke_access
from config import STRIPE_SECRET_KEY, Tariff
from database import (
    get_stale_recurring,
    get_subscription_status,
    mark_reminder_sent,
    update_subscription_end,
)
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

stripe.api_key = STRIPE_SECRET_KEY

#
# Частота проверки в секундах
#
CHECK_TIME = 300


async def send_reminders(bot, reminder_users):

    for user in reminder_users:

        user_id = user["user_id"]

        auto_renew = (
            user["tariff"] == Tariff.RECURRING.value
            and not user["cancel"]
        )

        try:

            if auto_renew:
#
# Сообщение напоминалки об автопродлении подписки
#
                await bot.send_message(
                    user_id,
                    "⏳ Подписка на канал будет автоматически продлена через 2 дня.",
                )

            else:
#
# Сообщение напоминалки пользователю продлить подписку
#
                await bot.send_message(
                    user_id,
                    "⏳ Подписка на канал истечёт через 2 дня.",
                    reply_markup=InlineKeyboardMarkup(
                        [[
                            InlineKeyboardButton(
                                "⭐ Продлить подписку",
                                callback_data="buy_subscription",
                            )
                        ]]
                    ),
                )

        except Exception as e:

            print("Reminder error:", user_id, e)

        finally:
            # Помечаем в любом случае, чтобы не долбить тех, кто заблокировал бота
            mark_reminder_sent(user_id)


async def reconcile_recurring(bot):
    """
    Страховка на случай потерянных вебхуков: если дата recurring давно прошла,
    спрашиваем у Stripe, что с подпиской на самом деле.
    """

    for user_id, sub_id in get_stale_recurring():

        try:

            sub = await asyncio.to_thread(
                stripe.Subscription.retrieve,
                sub_id,
            )

            status = sub["status"]

            if status in ("canceled", "incomplete_expired", "unpaid"):

                await revoke_access(bot, user_id)

            elif status in ("active", "trialing"):

                # Пропустили invoice.paid: просто обновляем дату
                end = datetime.fromtimestamp(
                    sub["items"]["data"][0]["current_period_end"]
                )

                update_subscription_end(
                    user_id,
                    end.strftime("%Y-%m-%d %H:%M:%S"),
                )

            # past_due: Stripe ещё пытается списать, доступ не трогаем

        except Exception as e:

            print("Reconcile error:", user_id, e)


async def check_expired_subscriptions(bot):

    while True:

        try:

            print("Checking expired subs")

            expired_users, reminder_users = get_subscription_status()

            print("Expired ", expired_users)
            print("Reminder ", reminder_users)

            await send_reminders(bot, reminder_users)

            # Только trial / one_time. Recurring заканчивает Stripe.
            for user in expired_users:

                await revoke_access(bot, user["user_id"])

                print(
                    "Удален пользователь с истекшей подпиской:",
                    user["user_id"],
                )

            await reconcile_recurring(bot)

        except Exception as e:

            # Цикл не должен умирать из-за одной ошибки
            print("Checker error:", e)

        await asyncio.sleep(CHECK_TIME)