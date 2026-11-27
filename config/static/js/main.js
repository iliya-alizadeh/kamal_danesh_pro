
document.addEventListener("DOMContentLoaded", function () {

    // =====================================
    // تب‌های ورود و ثبت‌نام
    // =====================================

    const authTabs = document.querySelectorAll("[data-auth-tab]");
    const loginForm = document.getElementById("loginForm");
    const registerForm = document.getElementById("registerForm");

    authTabs.forEach(function (tab) {
        tab.addEventListener("click", function () {

            const selected = tab.dataset.authTab;

            authTabs.forEach(item => item.classList.remove("on"));
            tab.classList.add("on");

            if (loginForm && registerForm) {
                loginForm.classList.toggle("hidden", selected !== "login");
                registerForm.classList.toggle("hidden", selected !== "register");
            }
        });
    });


    // =====================================
    // تغییر پوسته
    // =====================================

    const themeButton = document.getElementById("themeToggle");

    if (themeButton) {
        themeButton.addEventListener("click", function () {
            document.body.classList.toggle("dark-theme");
        });
    }


    // =====================================
    // منوی پروفایل
    // =====================================

    const profileButton = document.querySelector(".kd-profile");
    const profileMenu = document.querySelector(".kd-profile-menu");

    if (profileButton && profileMenu) {
        profileButton.addEventListener("click", function () {
            profileMenu.classList.toggle("open");
        });
    }

    // =====================================
    // تایمر مطالعه
    // =====================================
    // تایمر در قالب timer.html مدیریت می‌شود.
    // عمداً اینجا هیچ رویدادی برای تایمر ثبت نمی‌کنیم.
    // تا دو تایمر هم‌زمان روی یک نمایشگر اجرا نشوند.

});
