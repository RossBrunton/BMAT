"use strict";

(function() {
    var input = document.getElementById("id_file");
    var tags = document.getElementById("id_use_tags");
    var status = document.getElementById("import-status");

    if(!window.FileReader || !input.closest || !("content" in document.createElement("template"))) return;

    input.addEventListener("change", function() {
        var file = input.files[0];
        status.textContent = "";
        input.setCustomValidity("");
        tags.disabled = false;
        if(!file || file.size > Number(status.dataset.limit)) return;

        var reader = new FileReader();
        reader.onload = function() {
            if(input.files[0] !== file) return;

            // Keep the imported markup in a detached template. Never render it.
            var template = document.createElement("template");
            template.innerHTML = reader.result;
            var links = template.content.querySelectorAll("dt a[href]");
            var found = false;
            var hasTags = false;
            for(var i = 0; i < links.length; i++) {
                if(links[i].closest("dt, dd, dl, h3").localName !== "dt") continue;
                if(!links[i].getAttribute("href").trim()) continue;
                found = true;
                if(/[^,\s]/.test(links[i].getAttribute("tags") || "")) {
                    hasTags = true;
                    break;
                }
            }

            tags.disabled = !hasTags;
            if(!found) {
                status.textContent = "No bookmarks found. Choose an HTML bookmark export.";
                input.setCustomValidity(status.textContent);
            }else{
                status.textContent = hasTags ? "Tags available." : "No tags in this file.";
            }
        };
        reader.readAsText(file);
    });
})();
