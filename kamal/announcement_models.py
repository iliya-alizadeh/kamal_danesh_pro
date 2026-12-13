
from django.conf import settings
from django.db import models
from django.utils import timezone


class Announcement(models.Model):

    AUDIENCE_CHOICES = [
        ('all', 'همه کاربران'),
        ('students', 'دانش‌آموزان'),
        ('teachers', 'دبیران'),
        ('classroom', 'یک کلاس مشخص'),
    ]

    PRIORITY_CHOICES = [
        ('normal', 'عادی'),
        ('important', 'مهم'),
        ('urgent', 'فوری'),
    ]

    title = models.CharField(
        max_length=200,
        verbose_name='عنوان اطلاعیه'
    )

    content = models.TextField(
        verbose_name='متن اطلاعیه'
    )

    audience = models.CharField(
        max_length=20,
        choices=AUDIENCE_CHOICES,
        default='all',
        verbose_name='مخاطبان'
    )

    classroom = models.ForeignKey(
        'ClassRoom',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='announcements',
        verbose_name='کلاس مقصد'
    )

    priority = models.CharField(
        max_length=15,
        choices=PRIORITY_CHOICES,
        default='normal',
        verbose_name='اهمیت'
    )

    is_published = models.BooleanField(
        default=False,
        verbose_name='منتشر شده'
    )

    is_pinned = models.BooleanField(
        default=False,
        verbose_name='سنجاق شده'
    )

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='created_announcements',
        verbose_name='ایجادکننده'
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='تاریخ ایجاد'
    )

    published_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name='تاریخ انتشار'
    )

    updated_at = models.DateTimeField(
        auto_now=True,
        verbose_name='آخرین ویرایش'
    )

    def save(self, *args, **kwargs):
        if self.is_published and self.published_at is None:
            self.published_at = timezone.now()

        if not self.is_published:
            self.published_at = None

        super().save(*args, **kwargs)

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = 'اطلاعیه'
        verbose_name_plural = 'اطلاعیه‌ها'
        ordering = ['-is_pinned', '-created_at']


class AnnouncementRead(models.Model):

    announcement = models.ForeignKey(
        Announcement,
        on_delete=models.CASCADE,
        related_name='read_records',
        verbose_name='اطلاعیه'
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='announcement_reads',
        verbose_name='کاربر'
    )

    read_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='زمان مطالعه'
    )

    class Meta:
        verbose_name = 'مطالعه اطلاعیه'
        verbose_name_plural = 'مطالعات اطلاعیه'
        constraints = [
            models.UniqueConstraint(
                fields=['announcement', 'user'],
                name='unique_announcement_user_read'
            )
        ]

    def __str__(self):
        return f'{self.user} - {self.announcement}'


class AnnouncementDismissal(models.Model):
    """
    ثبت تأیید کاربر برای بستن پنجره اطلاعیه.
    این وضعیت به معنی خوانده‌شدن اطلاعیه نیست.
    """

    announcement = models.ForeignKey(
        Announcement,
        on_delete=models.CASCADE,
        related_name='dismissal_records',
        verbose_name='اطلاعیه'
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='announcement_dismissals',
        verbose_name='کاربر'
    )

    dismissed_at = models.DateTimeField(
        auto_now_add=True,
        verbose_name='زمان تأیید'
    )

    class Meta:
        verbose_name = 'تأیید پنجره اطلاعیه'
        verbose_name_plural = 'تأییدهای پنجره اطلاعیه'
        constraints = [
            models.UniqueConstraint(
                fields=['announcement', 'user'],
                name='unique_announcement_user_dismissal'
            )
        ]

    def __str__(self):
        return f'{self.user} - {self.announcement}'
