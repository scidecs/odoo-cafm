/* Two small helpers for the phone pages: send a photo as soon as it is taken, and draw a signature. */
(function () {
    "use strict";
    document.querySelectorAll("input[data-send]").forEach(function (input) {
        input.addEventListener("change", function () {
            if (input.files.length) {
                input.form.submit();
            }
        });
    });
    document.querySelectorAll("form").forEach(function (form) {
        form.addEventListener("submit", function () {
            setTimeout(function () {
                form.querySelectorAll("button[type=submit]").forEach(function (button) { button.disabled = true; });
            }, 0);
        });
    });
    window.addEventListener("pageshow", function () {
        document.querySelectorAll("button[type=submit]").forEach(function (button) { button.disabled = false; });
    });
    var canvas = document.getElementById("cafm_signature");
    if (!canvas) {
        return;
    }
    var pen = canvas.getContext("2d"), field = document.getElementById("cafm_signature_value"), drawing = false;
    pen.lineWidth = 3;
    pen.lineCap = "round";
    pen.strokeStyle = "#14213d";
    function at(event) {
        var box = canvas.getBoundingClientRect();
        return [(event.clientX - box.left) * canvas.width / box.width, (event.clientY - box.top) * canvas.height / box.height];
    }
    canvas.addEventListener("pointerdown", function (event) {
        drawing = true;
        canvas.setPointerCapture(event.pointerId);
        pen.beginPath();
        pen.moveTo.apply(pen, at(event));
        event.preventDefault();
    });
    canvas.addEventListener("pointermove", function (event) {
        if (drawing) {
            pen.lineTo.apply(pen, at(event));
            pen.stroke();
            field.value = canvas.toDataURL("image/png");
        }
    });
    ["pointerup", "pointercancel"].forEach(function (name) {
        canvas.addEventListener(name, function () { drawing = false; });
    });
    document.getElementById("cafm_signature_clear").addEventListener("click", function () {
        pen.clearRect(0, 0, canvas.width, canvas.height);
        field.value = "";
    });
})();
