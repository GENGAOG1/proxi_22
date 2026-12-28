document.addEventListener("DOMContentLoaded", () => {

    // Initialize Lucide icons
    if (window.lucide) {
        lucide.createIcons();
    }

    // Confirm before deleting links
    document.querySelectorAll("[data-confirm]").forEach(form => {

        form.addEventListener("submit", event => {

            const message = form.dataset.confirm;

            if (!confirm(message)) {
                event.preventDefault();
            }

        });

    });

    // Small entrance animations
    const cards = document.querySelectorAll(
        ".social-card, .panel, .stat-card"
    );

    cards.forEach((card, index) => {
        card.style.animation = `appear .5s ease ${index * 0.04}s both`;
    });

});
