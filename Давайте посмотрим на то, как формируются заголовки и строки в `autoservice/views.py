        writer = csv.writer(response, delimiter=";")
        writer.writerow(
            [
                "ID",
                "Клиент",
                "Автомобиль",
                "Услуга",
                "Механик",
                "Время записи",
                "Статус",
            ]
        )

        for app in queryset:
            writer.writerow(
                [
                    sanitize_csv_value(app.id),
                    sanitize_csv_value(app.client.username),
                    sanitize_csv_value(str(app.car)),
                    sanitize_csv_value(app.service.name),
                    sanitize_csv_value(app.mechanic.full_name if app.mechanic else "-"),
                    sanitize_csv_value(app.scheduled_at.strftime("%Y-%m-%d %H:%M")),
                    sanitize_csv_value(app.get_status_display()),
                ]
            )
