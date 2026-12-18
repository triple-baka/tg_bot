import stripe
from config import (
    CHANNEL_ID,
    DOMAIN,
    OWNER_IDS,
    STRIPE_PRICE_RECURRING_ID,
    STRIPE_SECRET_KEY,
    STRIPE_TRIAL_PRICE_ID,
    Tariff
)
from database import (
    deactivate_subscription,
    get_subscription_id,
    get_subscription_info,
    get_user_tariff,
    has_used_trial,
    add_user,
    add_user_tag,
    add_message
)
from telegram import InlineKeyboardButton, InlineKeyboardMarkup

stripe.api_key = STRIPE_SECRET_KEY


#
# Функция для создания платежа с помощью Stripe
#

async def create_checkout(
    user_id,
    tariff: Tariff,
):

    print(
        "START create_checkout:",
        user_id,
        tariff,
        tariff.value,
    )

    common_metadata = {
        "telegram_user_id": str(user_id),
        "tariff": tariff.value,
    }

    print(
        "Creating Stripe session..."
    )

    if tariff == Tariff.TRIAL:

        session = stripe.checkout.Session.create(
            mode="payment",
            line_items=[
                {
                    "price": STRIPE_TRIAL_PRICE_ID,
                    "quantity": 1,
                }
            ],
            metadata=common_metadata,
            payment_intent_data={
                "metadata": common_metadata,
            },
            success_url=f"{DOMAIN}/success",
            cancel_url=f"{DOMAIN}/cancel",
            client_reference_id=str(user_id),
        )

    elif tariff == Tariff.RECURRING:

        session = stripe.checkout.Session.create(
            mode="subscription",
            line_items=[
                {
                    "price": STRIPE_PRICE_RECURRING_ID,
                    "quantity": 1,
                }
            ],
            metadata=common_metadata,
            subscription_data={
                "metadata": common_metadata,
            },
            success_url=f"{DOMAIN}/success",
            cancel_url=f"{DOMAIN}/cancel",
            client_reference_id=str(user_id),
        )

    else:

        raise ValueError(
            f"Unknown tariff: {tariff}"
        )

    print(
        "Created checkout:",
        tariff.value,
        session.id,
    )

    print(
        "SESSION URL:",
        session.url,
    )

    print(
        "SESSION URL TYPE:",
        type(session.url),
    )

    if not session.url:

        raise RuntimeError(
            f"Stripe returned empty session.url: {session.id}"
        )

    print(
        "Returning checkout URL..."
    )

    return session.url

#
# Функция-обработчик когда юзер стартует бота
#

async def user_start(update, context):

    user = update.effective_user

    # Сохраняем пользователя в базе
    add_user(user)

    # Добавляем тег, если пользователь ещё без подписки
    info = get_subscription_info(user.id)

    if not info or not info.get("is_subscribed"):
        add_user_tag(user.id, "#без_подписки")

    print(
        f"User started bot: "
        f"id={user.id}, "
        f"username={user.username}"
    )

#
# Кнопки под сообщением
#

    keyboard = [
        [
            InlineKeyboardButton(
                "💼 Личный кабинет",
                callback_data="cabinet",
            )
        ],
        [
            InlineKeyboardButton(
                "⭐ Купить подписку",
                callback_data="buy_subscription",
            )
        ],
        [
            InlineKeyboardButton(
                "💬 Задать вопрос",
                callback_data="contact_owner",
            )
        ],
    ]

#
# Сообщение при старте бота
#

    await update.message.reply_text(
        """Добро пожаловать!
В этом боте вы можете оформить подписку на Клуб “Лучшая жизнь” и следить за ней после оформления. Здесь же вы можете заать вопрос мне - о Клубе или вообще. И сюда будет приходить полезная информация, о Клубе и вообще 😊

Пожалуйста, не удаляйте этот бот из ваших подписок, это может сбить систему с толка 🙏 Спамить не буду!

Выберите, что вы хотели бы сделать сейчас 👇
""",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )


#
# Функция что обрабатывает нажатия на кнопки
#
async def user_button(
    update,
    context,
):

    query = update.callback_query

    await query.answer()

    data = query.data

        # Возврат в главное меню
    if data == "user_back":
        context.user_data["chat_mode"] = False
        keyboard = [
            [InlineKeyboardButton("💼 Личный кабинет", callback_data="cabinet")],
            [InlineKeyboardButton("⭐ Купить подписку", callback_data="buy_subscription")],
            [InlineKeyboardButton("💬 Задать вопрос", callback_data="contact_owner")],
        ]

        await query.message.reply_text(
            "Выберите, что вы хотели бы сделать 👇",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )

        return True
#
# Отображение личного кабинета при нажатии на кнопку (если юзер подписан)
#
    if data == "cabinet":

        info = get_subscription_info(query.from_user.id)

        if not info:

            info = {"is_subscribed": False}

        if info["is_subscribed"]:

#
# Текст сообщения личного кабинета
#

            text = (
                "💼 <b>Личный кабинет</b>\n\n"
                "✅ Подписка активна\n\n"
                f"📦 Тариф: {info['tariff']}\n"
                f"📅 До: {info['until']}\n"
                f"⏳ Осталось: {info['days_left']} дн."
            )

#
# Кнопки в личном кабинете
#
            keyboard = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "❌ Отменить подписку",
                            callback_data="cabinet_cancel",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "💬 Задать вопрос",
                            callback_data="contact_owner",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "⬅️ Назад",
                            callback_data="user_back",
                        )
                    ],
                ]
            )

        else:

#
# Сообщение если пользователь не подписан
#
            text = "💼 <b>Личный кабинет</b>\n\n" "❌ У вас нет активной подписки."

#
# Кнопки если пользователь не подписан
#
            keyboard = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "⭐ Купить подписку",
                            callback_data="buy_subscription",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "💬 Задать вопрос",
                            callback_data="contact_owner",
                        )
                    ],
                    [
                        InlineKeyboardButton(
                            "⬅️ Назад",
                            callback_data="user_back",
                        )
                    ],
                ]
            )

        await query.message.reply_text(
            text,
            parse_mode="HTML",
            reply_markup=keyboard,
        )

        return True

#
# Обработка отмены подписки
#
    if data == "cabinet_cancel":

        user_id = query.from_user.id
        keyboard = [[InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data="user_back",
        )]]
        
        try:

            tariff = get_user_tariff(user_id)

#
# Отмена повторяющегося платежа
#
            if tariff == Tariff.RECURRING.value:

                subscription_id = get_subscription_id(user_id)

                if subscription_id:

                    stripe.Subscription.modify(
                        subscription_id,
                        cancel_at_period_end=True,
                    )

                await query.message.reply_text(
                    "✅ Вы остановили подписку\n\n"
                    "Доступ останется до конца оплаченного периода.",
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )

                return True

#
# Обработка пробного тарифа/одноразового платежа
#
            else:

                await context.bot.ban_chat_member(
                    CHANNEL_ID,
                    user_id,
                )

                await context.bot.unban_chat_member(
                    CHANNEL_ID,
                    user_id,
                )

                deactivate_subscription(user_id)

#
# Сообщение-подтверждение отмены тарифа
#
                await query.message.reply_text(
                    "✅ Подписка остановлена.\n\n" "Доступ к материалам Клуба закрыт",
                    reply_markup=InlineKeyboardMarkup(keyboard)
                )

                return True

        except Exception as e:

#
# Сообщение на случай ошибки отмены (в основном для тестировки)
#
            await query.message.reply_text(f"Ошибка отмены: {e}", reply_markup=InlineKeyboardMarkup(keyboard))

        return True

#
# Обработка нажатия на кнопку "Сообщение владельцу"
#
    if data == "contact_owner":
        keyboard = [[InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data="user_back",
        )]]
        context.user_data["chat_mode"] = True

#
# Сообщение после которого пользователь может написать владельцу 
#
        await query.message.reply_text("Задайте мне вопрос 👇", reply_markup=InlineKeyboardMarkup(keyboard))

        return True

#
# Обработка нажатия на кнопку "Купить подписку"
#
    if data == "buy_subscription":

#
# Кнопки для покупки подписки
#
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton(
                        "🎁 Пробная подписка на 15 дней",
                        callback_data="buy_trial",
                    )
                ],
                [
                    InlineKeyboardButton(
                        "🔄 Ежемесячная подписка",
                        callback_data="buy_recurring",
                    )
                ],
                [InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data="user_back",
                )],
            ]
        )

#
# Текст сообщения меню покупки подписки
#
        await query.message.reply_text(
            """У вас есть возможность сразу оформить ежемесячную подписку за 10 фунтов. Бот будет напоминать о ее возобновлении в конце каждого месяца. Остановить подписку вы сможете в любой момент.

Либо же если вы сомневаетесь - есть вариант пробной подписки: полный доступ к материалам Клуба на 15 дней за 5 фунтов. Воспользоваться ею можно только один раз.

Какую подписку выберете? 👇
""",
            reply_markup=keyboard,
        )

        return True

#
# Обработка покупки пробного доступа
#
    if data == "buy_trial":
        keyboard = [[InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data="user_back",
        )]]
        if has_used_trial(query.from_user.id):

            await query.message.reply_text("❌ Вы уже использовали пробный период.", reply_markup=InlineKeyboardMarkup(keyboard))

            return True

        url = await create_checkout(
            query.from_user.id,
            Tariff.TRIAL,
        )

#
# Подтверждение получения пробного доступа (сообщение)
#
        await query.message.reply_text(
            "Trial доступ:",

#
# Кнопка для оплаты пробной подписки
#
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🎁 Получить пробную подписку",
                            url=url,
                        )
                    ],
                    [InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data="user_back",
                    )]
                ]
            ),
        )

        return True
#
# Обработка покупки повторяющимся платежом
#
    if data == "buy_recurring":

        url = await create_checkout(
            query.from_user.id,
            Tariff.RECURRING,
        )

#
# Сообщение покупки повторяющимся платежом
#
        await query.message.reply_text(
            "Ежемесячная подписка:",
#
# Кнопка покупки повторяющимся платежом
#
            reply_markup=InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            "🔄 Оформить подписку",
                            url=url,
                        )
                    ],
                    [InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data="user_back",
                    )]
                ]
            ),
        )

        return True

    return False

#
# Функция что обрабатывает сообщения отправленые юзером владельцу
#
async def user_message(
    update,
    context,
):
    if not context.user_data.get("chat_mode"):
        return

    user = update.effective_user
    text = update.message.text

    add_message(user.id, "user", text)
    sent = False

    for OWNER_ID in OWNER_IDS:

        try:

#
# Сообщение от пользователя владельцу
#
            await context.bot.send_message(
                OWNER_ID,
                f"Новое сообщение\n\n"
                f"Пользователь: {user.first_name}\n"
                f"ID: {user.id}\n\n"
                f"{text}",
                reply_markup=InlineKeyboardMarkup([[
                        InlineKeyboardButton(
                            "↩️ Ответить пользователю",
                            callback_data=f"conv_open_{user.id}",
                        )
                    ]
                ]),
            )

            sent = True

        except Exception as e:

#
# Сообщение пользователю в случае ошибки
#
            print(f"Ошибка отправки вопроса {OWNER_ID}:", e)

    if sent:
#
# Сообщение пользователю в случае успешной отправки
#
        await update.message.reply_text("Сообщение отправлено.")

    else:
#
# Сообщение пользователю в случае ошибки
#
        await update.message.reply_text("❌ Не удалось отправить ваш вопрос")

    context.user_data["chat_mode"] = False
