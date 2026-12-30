// سامانه انبارداری — تعویض تم و ردیف‌های پویای فرم‌ها
(function () {
  "use strict";

  // --- تم روشن/تیره: انتخاب ذخیره‌شده، وگرنه ترجیح سیستم ---
  var root = document.documentElement;
  function applyTheme(theme) {
    root.setAttribute("data-theme", theme);
    try { localStorage.setItem("inventory-theme", theme); } catch (e) {}
    document.cookie = "inventory-theme=" + theme + ";path=/;max-age=31536000;samesite=lax";
  }
  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      applyTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark");
    });
  });

  // --- منوی همبرگری موبایل ---
  var navToggle = document.querySelector("[data-nav-toggle]");
  var mainNav = document.getElementById("main-nav");
  if (navToggle && mainNav) {
    navToggle.addEventListener("click", function () {
      var open = mainNav.classList.toggle("open");
      navToggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
    mainNav.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", function () {
        mainNav.classList.remove("open");
        navToggle.setAttribute("aria-expanded", "false");
      });
    });
  }

  // --- افزودن ردیف به فرم‌ست‌ها (اقلام انتقال و فاکتور) ---
  document.querySelectorAll("[data-add-row]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var prefix = btn.getAttribute("data-add-row");
      var total = document.getElementById("id_" + prefix + "-TOTAL_FORMS");
      var template = document.getElementById(prefix + "-empty-form");
      var body = document.getElementById(prefix + "-rows");
      if (!total || !template || !body) return;
      var index = parseInt(total.value, 10);
      var html = template.innerHTML.replace(/__prefix__/g, index);
      var row = document.createElement("tr");
      row.innerHTML = html;
      body.appendChild(row);
      total.value = index + 1;
      bindRow(row);
      recalc();
    });
  });

  // --- حذف ردیف از فرم‌ست‌ها ---
  // ردیف ذخیره‌شده: چک‌باکس DELETE تیک می‌خورد و ردیف پنهان می‌شود تا
  // فرم‌ست هنگام ثبت آن را حذف کند. ردیف جدید: از DOM برداشته می‌شود و
  // شماره ردیف‌های بعدی و TOTAL_FORMS اصلاح می‌شوند.
  document.addEventListener("click", function (event) {
    var btn = event.target.closest("[data-delete-row]");
    if (!btn) return;
    var row = btn.closest("tr");
    var body = row ? row.parentElement : null;
    if (!row || !body || !/-rows$/.test(body.id)) return;
    var prefix = body.id.replace(/-rows$/, "");
    var del = row.querySelector('input[type="checkbox"][name$="-DELETE"]');
    var idInput = row.querySelector('input[type="hidden"][name$="-id"]');
    if (del && idInput && idInput.value) {
      del.checked = true;
      row.style.display = "none";
      recalc();
      return;
    }
    row.remove();
    var total = document.getElementById("id_" + prefix + "-TOTAL_FORMS");
    var initialEl = document.getElementById("id_" + prefix + "-INITIAL_FORMS");
    var initial = initialEl ? parseInt(initialEl.value, 10) || 0 : 0;
    var rows = body.querySelectorAll("tr");
    var pattern = new RegExp("(" + prefix + "-)\\d+(-)", "g");
    rows.forEach(function (r, i) {
      if (i < initial) return;
      r.querySelectorAll("[name],[id],[for]").forEach(function (el) {
        ["name", "id", "for"].forEach(function (attr) {
          var value = el.getAttribute(attr);
          if (value) el.setAttribute(attr, value.replace(pattern, "$1" + i + "$2"));
        });
      });
    });
    if (total) total.value = rows.length;
    recalc();
  });

  // --- قیمت پیش‌فرض کالا و محاسبه جمع فاکتور ---
  var priceData = {};
  var priceEl = document.getElementById("product-prices");
  if (priceEl) {
    try { priceData = JSON.parse(priceEl.textContent); } catch (e) { priceData = {}; }
  }
  var invoiceType = priceEl ? priceEl.getAttribute("data-invoice-type") : "sale";

  function fa(n) {
    return Math.round(n).toLocaleString("fa-IR");
  }
  function recalc() {
    var subtotal = 0;
    document.querySelectorAll("#items-rows tr").forEach(function (row) {
      var qty = parseFloat((row.querySelector(".qty-input") || {}).value) || 0;
      var price = parseFloat((row.querySelector(".price-input") || {}).value) || 0;
      var del = row.querySelector('input[type="checkbox"][name$="-DELETE"]');
      var line = del && del.checked ? 0 : qty * price;
      subtotal += line;
      var cell = row.querySelector(".line-total");
      if (cell) cell.textContent = fa(line);
    });
    var discount = parseFloat((document.getElementById("id_discount_percent") || {}).value) || 0;
    var tax = parseFloat((document.getElementById("id_tax_percent") || {}).value) || 0;
    var discountAmount = subtotal * discount / 100;
    var taxAmount = (subtotal - discountAmount) * tax / 100;
    var set = function (id, value) {
      var el = document.getElementById(id);
      if (el) el.textContent = fa(value);
    };
    set("js-subtotal", subtotal);
    set("js-discount", discountAmount);
    set("js-tax", taxAmount);
    set("js-grand", subtotal - discountAmount + taxAmount);
  }
  function bindRow(scope) {
    scope.querySelectorAll(".product-select").forEach(function (select) {
      select.addEventListener("change", function () {
        var row = select.closest("tr");
        var priceInput = row ? row.querySelector(".price-input") : null;
        var prices = priceData[select.value];
        if (priceInput && prices && !priceInput.value) {
          priceInput.value = invoiceType === "purchase" ? prices.purchase : prices.sale;
        }
        recalc();
      });
    });
    scope.querySelectorAll(".qty-input,.price-input,input[name$='-DELETE']")
      .forEach(function (input) { input.addEventListener("input", recalc); });
  }
  bindRow(document);
  ["id_discount_percent", "id_tax_percent"].forEach(function (id) {
    var el = document.getElementById(id);
    if (el) el.addEventListener("input", recalc);
  });
  recalc();
})();
