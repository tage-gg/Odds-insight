() => {
    // Read only rendered event cards, including the sportsbook's open shadow root.
    const roots = [document];
    for (let i = 0; i < roots.length; i++) {
        for (const element of roots[i].querySelectorAll('*')) {
            if (element.shadowRoot) roots.push(element.shadowRoot);
        }
    }
    return roots.flatMap(root => Array.from(root.querySelectorAll('[class*="EventBoxContainerBase-"]')).map(card => {
        const text = selector => card.querySelector(selector)?.textContent.trim() || '';
        return {
            sport: card.querySelector('img[src*="#soccer"]') ? 'soccer' : '',
            league: text('[class*="CategoryChampionship-sc-"]'),
            date: text('[class*="DateTime-sc-"]'),
            teams: Array.from(card.querySelectorAll('[class*="CompetitorNameBase-"]')).map(el => el.textContent.trim()),
            markets: Array.from(card.querySelectorAll('[class*="MarketContainer-sc-"]')).map(market =>
                Array.from(market.querySelectorAll('button')).map(button => ({
                    label: button.querySelector('[class*="OddLabel-"]')?.textContent.trim() || '',
                    price: button.querySelector('[class*="OddValue-"]')?.textContent.trim() || '',
                    disabled: button.disabled || button.getAttribute('aria-disabled') === 'true',
                }))
            ),
        };
    }));
}
