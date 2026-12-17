from datetime import datetime, timedelta

import bot_instance
import stripe
from access import revoke_access
from config import CHANNEL_ID, STRIPE_SECRET_KEY, STRIPE_WEBHOOK_SECRET, Tariff
from database import (
    activate_subscription,
    get_subscription_id,
    mark_trial_used,
    set_cancel_at_period_end,
)
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

stripe.api_key = STRIPE_SECRET_KEY


router = APIRouter()


def _invoice_subscription_id(invoice):
    """
    В старых версиях Stripe API это invoice.subscription,
    в новых — invoice.parent.subscription_details.subscription.
    """
    sub_id = invoice.get("subscription")

    if sub_id:
        return sub_id

    parent = invoice.get("parent") or {}
    details = parent.get("subscription_details") or {}

    return details.get("subscription")


def _period_end(subscription):
    return datetime.fromtimestamp(
        subscription["items"]["data"][0]["current_period_end"]
    )


@router.post("/stripe/webhook")
async def stripe_webhook(request: Request):

    payload = await request.body()

    sig = request.headers.get("Stripe-Signature")

    try:

        event = stripe.Webhook.construct_event(
            payload,
            sig,
            STRIPE_WEBHOOK_SECRET,
        )

    except Exception as e:

        print("Webhook error:", e)

        # 400, чтобы Stripe видел ошибку и ретраил
        return JSONResponse({"error": str(e)}, status_code=400)

    event_type = event["type"]
    bot = bot_instance.telegram_bot

#
# НОВАЯ ПОКУПКА
#
    if event_type == "checkout.session.completed":

        session = event["data"]["object"]

        telegram_user_id = int(session["client_reference_id"])

        metadata = session["metadata"]

        tariff = metadata["tariff"] if "tariff" in metadata else None

#
# fallback для payment
#
        payment_intent_id = getattr(session, "payment_intent", None)

        if not tariff and payment_intent_id:
            payment_intent = stripe.PaymentIntent.retrieve(payment_intent_id)

            tariff = payment_intent.metadata.get("tariff")

        if not tariff:

            tariff = "UNKNOWN"

        subscription_id = None

#
# RECURRING
#
        if session["mode"] == "subscription":

            subscription = stripe.Subscription.retrieve(session["subscription"])
            expires = _period_end(subscription)

            subscription_id = session["subscription"]

#
# TRIAL / ONE_TIME
#
        else:
            expires = (datetime.now() + timedelta(days=15)).replace(microsecond=0)

        activate_subscription(
            telegram_user_id,
            expires.strftime("%Y-%m-%d %H:%M:%S"),
            tariff,
            subscription_id,
        )

        if tariff == Tariff.TRIAL.value:

            mark_trial_used(telegram_user_id)

        invite = await bot.create_chat_invite_link(
            chat_id=CHANNEL_ID,
            member_limit=1,
        )

#
# Сообщение со ссылкой на канал после успешной оплаты
#
        await bot.send_message(
            chat_id=telegram_user_id,
            text=(
                "✅ Ваша подписка активирована!\n\n"
                f"Тариф: {tariff}\n\n"
                "Ссылка на канал:\n"
                f"{invite.invite_link}"
            ),
        )

        print("Activated:", telegram_user_id, tariff)

#
# Продление повторяющегося платежа
#
    elif event_type == "invoice.paid":

        invoice = event["data"]["object"]

        billing_reason = invoice.get("billing_reason")

        if billing_reason != "subscription_cycle":
            return {"received": True}

        subscription_id = _invoice_subscription_id(invoice)

        if not subscription_id:
            print("invoice.paid without subscription id")
            return {"received": True}

        subscription = stripe.Subscription.retrieve(subscription_id)

        telegram_user_id = int(subscription.metadata["telegram_user_id"])

        expires = _period_end(subscription)

        activate_subscription(
            telegram_user_id,
            expires.strftime("%Y-%m-%d %H:%M:%S"),
            Tariff.RECURRING.value,
            subscription_id,
        )

#
# Если пользователя уже нет в канале (убрали вручную / по ошибке),
# вместе с продлением отправляем новую ссылку
#
        in_channel = True

        try:
            member = await bot.get_chat_member(CHANNEL_ID, telegram_user_id)
            in_channel = member.status not in ("left", "kicked")
        except Exception as e:
            print("get_chat_member error:", e)
            in_channel = False

        text = "✅ Подписка продлена!"

        if not in_channel:

            invite = await bot.create_chat_invite_link(
                chat_id=CHANNEL_ID,
                member_limit=1,
            )

            text += f"\n\nСсылка на канал:\n{invite.invite_link}"

#
# Сообщение о продлении подписки с помощью повторяющегося платежа
#
        await bot.send_message(telegram_user_id, text)

        print("Renewed:", telegram_user_id)

#
# Не удалось списать оплату
#
    elif event_type == "invoice.payment_failed":

        invoice = event["data"]["object"]

        subscription_id = _invoice_subscription_id(invoice)

        if subscription_id:

            subscription = stripe.Subscription.retrieve(subscription_id)

            telegram_user_id = int(subscription.metadata["telegram_user_id"])

            try:
                await bot.send_message(
                    telegram_user_id,
                    "⚠️ Не удалось списать оплату за подписку.\n\n"
                    "Проверьте карту: Stripe попробует списать ещё раз. "
                    "Если не получится, доступ будет закрыт.",
                )
            except Exception as e:
                print("payment_failed notify error:", e)

#
# ПОЛНАЯ ОТМЕНА RECURRING
#
    elif event_type == "customer.subscription.deleted":

        subscription = event["data"]["object"]

        telegram_user_id = int(subscription.metadata["telegram_user_id"])

        # Игнорируем удаление старой подписки, если у пользователя уже другая
        if get_subscription_id(telegram_user_id) != subscription["id"]:
            return {"received": True}

        await revoke_access(
            bot,
            telegram_user_id,
            "❌ Подписка закончилась.\n\n"
            "Чтобы снова получить доступ, оформите новую.",
        )

        print("Subscription deleted:", telegram_user_id)

#
# ОТКЛЮЧЕНИЕ / ВКЛЮЧЕНИЕ АВТОПРОДЛЕНИЯ
#
    elif event_type == "customer.subscription.updated":

        subscription = event["data"]["object"]
        previous = event["data"].get("previous_attributes") or {}

        # Реагируем только на реальное изменение флага, а не на любой update
        if "cancel_at_period_end" in previous:

            telegram_user_id = int(subscription.metadata["telegram_user_id"])

            if get_subscription_id(telegram_user_id) == subscription["id"]:

                cancel = bool(subscription["cancel_at_period_end"])

                set_cancel_at_period_end(telegram_user_id, cancel)

                if cancel:

                    expires = _period_end(subscription)

                    text = (
                        "⚠️ Автопродление отключено.\n\n"
                        "Доступ будет до:\n"
                        f"{expires.strftime('%d.%m.%Y %H:%M')}"
                    )

                else:

                    text = "✅ Автопродление снова включено."

                try:
                    await bot.send_message(telegram_user_id, text)
                except Exception as e:
                    print("updated notify error:", e)

                print("Cancel flag changed:", telegram_user_id, cancel)

    return {"received": True}