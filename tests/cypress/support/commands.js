// ***********************************************
// For more comprehensive examples of custom
// commands please read more here:
// https://on.cypress.io/custom-commands
// ***********************************************

/**
 * Create a new object and return the `id` attribute of the return.
 * @example
 * cy.createObjectAndGetId(('/api/fonts/new', {'name': 'New Font'})).then((fontId) => {})
 */
Cypress.Commands.add(
  'createObjectAndGetId',
  /**
   * Submit an API request to the given URL with the given body, returning a
   * wrapped instance of the returned object ID.
   * @param {string} url API URL to submit the POST request to.
   * @param {Object} body Object to send in the API request body.
   */
  (url, body) => {
    cy.request('POST', url, body).then((resp) => {
      // Reload page
      cy.reload();

      return cy.wrap(resp.body.id);
    });
  }
);

/**
 * Submit an API request to completely reset TCM.
 */
Cypress.Commands.add(
  'resetDatabase',
  () => cy.request('POST', '/api/reset')
);

Cypress.Commands.add('login', (url, username, password) => {
  cy.visit(url || '/login')

  // Type credentials
  cy.get("#username")
    .clear()
    .type(username || 'admin')
  cy.get('#password')
    .clear()
    .type(password || 'password')

  // Click log in button
  cy.contains('Login')
    .click()
});

Cypress.Commands.add(
  'createEmbyConnection',
  (enabled=false) => {
    cy.request(
      'POST',
      '/api/v2/connection/emby/new',
      {
        'name': 'Emby',
        'interface_type': 'Emby',
        'enabled': enabled,
        'url': 'http:/localhost:8096/',
        'api_key': 'abcdef',
      }
    );
  }
)

Cypress.Commands.add(
  'createJellyfinConnection',
  (enabled=false) => {
    cy.request(
      'POST',
      '/api/v2/connection/jellyfin/new',
      {
        'name': 'Jellyfin',
        'interface_type': 'Jellyfin',
        'enabled': enabled,
        'url': 'http:/localhost:8096/',
        'api_key': 'abcdef',
      }
    );
  }
)

Cypress.Commands.add(
  'createPlexConnection',
  (enabled=false) => {
    cy.request(
      'POST',
      '/api/v2/connection/plex/new',
      {
        'name': 'Plex',
        'interface_type': 'Plex',
        'enabled': enabled,
        'url': 'http:/localhost:8096/',
        'api_key': 'abcdef',
      }
    );
  }
)

/**
 * Create a new Connection to Sonarr.
 */
Cypress.Commands.add(
  'createSonarrConnection',
  (enabled=false) => {
    cy.request(
      'POST',
      '/api/v2/connection/sonarr/new',
      {
        'name': 'Sonarr',
        'interface_type': 'Sonarr',
        'enabled': enabled,
        'url': 'http:/localhost:8989/api/v3/',
        'api_key': 'abcdef',
      }
    );
  }
)

/**
 * Create a new Connection to TMDb. This uses the `TMDB_API_KEY` environment
 * variable as the API key.
 */
Cypress.Commands.add(
  'createTMDbConnection',
  /**
   * Create a new Connection to TMDb.
   * @param {boolean} enabled Whether to enable the Connection to TMDb.
   */
  (enabled=false) => {
    cy.request(
      'POST',
      '/api/v2/connection/tmdb/new',
      {
        'name': 'TMDb',
        'interface_type': 'TMDb',
        'enabled': enabled,
        'api_key': Cypress.env('TMDB_API_KEY') || 'abcdef',
      }
    );
  }
);

Cypress.Commands.add(
  'createTVDbConnection',
  (enabled=false) => {
    cy.request(
      'POST',
      '/api/v2/connection/tvdb/new',
      {
        'name': 'TVDb',
        'interface_type': 'TVDb',
        'enabled': enabled,
        'api_key': 'abcdef',
      }
    );
  }
);

/**
 * Enter the extra value for a given card type and label.
 */
Cypress.Commands.add(
  'selectExtra',
  /**
   * Enter the value of the given extra.
   * @param {Element} parentSelector Selector of the parent object containing
   * the extras to interact with.
   * @param {string} cardType Name of the card type to select. This should not
   * be the identifier, but the actual name - e.g. `Anime`.
   * @param {string} label Label of the extra to populate - e.g.
   * `Episode Text Font Size`.
   * @param {string} value Value to put into the extra input.
   */
  (parentObject, cardType, label, value) => {
    // Click tab for this card type
    parentObject.within(section => {
      cy.wrap(section)
        .find('.menu .item')
        .contains(cardType)
        .click()
    });

    parentObject.within((section) => {
      cy.wrap(section).find('.card-extras-type-select').then(($sel) => {
        const opt = [...$sel[0].options].find(
          (o) => o.textContent.trim() === cardType
            || o.textContent.includes(cardType)
            || o.value === cardType,
        );
        expect(opt, `card type option for ${cardType}`).to.exist;
        cy.wrap($sel).select(opt.value);
      });
      cy.wrap(section)
        .find('.card-extra-type-panel:not([hidden])')
        .contains('label', label)
        .closest('.field')
        .within(() => {
          cy.get('select.card-extra-native-select').then(($s) => {
            if ($s.length) {
              cy.wrap($s).select(value);
            } else {
              cy.get('input[type="text"]').clear().type(value).should('have.value', value);
            }
          });
        });
    })
  }
);

/**
 * Validate the extra value of the given card type / label.
 */
Cypress.Commands.add(
  'validateExtra',
  /**
   * Validate the value of the given extra.
   * @param {Element} parentSelector Selector of the parent object containing
   * the extras to interact with.
   * @param {string} cardType Name of the card type to select. This should not
   * be the identifier, but the actual name - e.g. `Anime`.
   * @param {string} label Label of the extra to validate - e.g.
   * `Episode Text Font Size`.
   * @param {string} value Value to validate is present in the extra input.
   */
  (parentObject, cardType, label, value) => {
    // Click tab for this card type
    parentObject.within(section => {
      cy.wrap(section)
        .find('.menu .item')
        .contains(cardType)
        .click()
    });

    parentObject.within((section) => {
      cy.wrap(section).find('.card-extras-type-select').then(($sel) => {
        const opt = [...$sel[0].options].find(
          (o) => o.textContent.trim() === cardType
            || o.textContent.includes(cardType)
            || o.value === cardType,
        );
        expect(opt, `card type option for ${cardType}`).to.exist;
        cy.wrap($sel).select(opt.value);
      });
      cy.wrap(section)
        .find('.card-extra-type-panel:not([hidden])')
        .contains('label', label)
        .closest('.field')
        .within(() => {
          cy.get('select.card-extra-native-select').then(($s) => {
            if ($s.length) {
              cy.wrap($s).should('have.value', value);
            } else {
              cy.get('input[type="text"]').should('have.value', value);
            }
          });
        });
    })
  }
);

/**
 * Custom command to select an option from a dropdown.
 * @example
 * cy.selectDropdown(
 *   '@templateContent',
 *   '.dropdown[data-value="card_type"]',
 *   'Anime'
 *  )
 */
Cypress.Commands.add(
  'selectDropdown',
  /**
   * Select an option from a dropdown.
   * @param {string} parentSelector - Parent selector which contains the dropdown
   * to interact with.
   * @param {string} dropdownSelector - Selector of the dropdown element to
   * click and query the text of.
   * @param {string} optionText - The display text of the dropdown option to
   * select.
   */
  (parentSelector, dropdownSelector, optionText) => {
    // Find parent
    cy.get(parentSelector)
      // Click dropdown
      .find(dropdownSelector)
      .click()
      // Find and click option
      .contains(optionText)
      .click({ force: true })

    // Find parent
    cy.get(parentSelector)
      // Verify dropdown shows option text
      .find(dropdownSelector)
      .should('contain', optionText)
  }
);

/**
 * Visit the Add Series page and wait for it to finish initializing.
 *
 * The Connection, Library, and Template dropdowns are populated
 * asynchronously (and re-initialized once all data has loaded), so
 * interacting with them before that point is racy - the dropdown menus
 * can be closed out from under Cypress mid-click.
 */
Cypress.Commands.add('visitAddPage', () => {
  cy.visit('/add');
  cy.get('#main-content').should('be.visible');

  // Templates are the last thing populated by the page's init function
  cy.get('#series-search [data-value="interface_id"] > .menu > .item')
    .should('have.length.at.least', 1);
  cy.get('#libraries-dropdown > .menu > .item').should('have.length.at.least', 1);
  cy.get('#templates-dropdown > .menu > .item').should('have.length.at.least', 1);
});

/**
 * Open a dropdown and click the item(s) with the given text.
 * @example
 * cy.selectDropdownItems('#libraries-dropdown', ['TV 4K', 'Anime'])
 */
Cypress.Commands.add(
  'selectDropdownItems',
  /**
   * @param {string} dropdownSelector - Selector of the dropdown element.
   * @param {string|string[]} itemTexts - Text (or texts) of the items to click.
   * The first item whose text contains each value is clicked.
   */
  (dropdownSelector, itemTexts) => {
    const texts = Array.isArray(itemTexts) ? itemTexts : [itemTexts];

    // Open the dropdown once, wait for the menu to be shown
    cy.get(dropdownSelector).click();
    cy.get(`${dropdownSelector} > .menu`).should('be.visible');

    // Click each item; multi-select dropdowns stay open between clicks
    texts.forEach((text) => {
      cy.get(`${dropdownSelector} > .menu > .item`)
        .filter(':visible')
        .contains(text)
        .click();
    });
  }
);

/**
 * Click the "New Connection" button for a connection type panel.
 * @param {number} index - Zero-based panel index (Emby=0, Jellyfin=1, ...).
 */
Cypress.Commands.add('clickNewConnectionButton', (index = 0) => {
  cy.get('.connection-add-btn').eq(index).click();
});

/**
 * Expand a connection card in a connection list.
 * @param {string} connectionType - Connection list id prefix (e.g. "emby").
 * @param {number} index - Zero-based card index.
 */
Cypress.Commands.add('expandConnectionCard', (connectionType, index = 0) => {
  cy.wait(125);
  cy.get(`#${connectionType}-connections .connection-title`).eq(index).click();
});

/**
 * Set a boolean connection form toggle by input name.
 * @param {string} connectionType - Connection list id prefix (e.g. "emby").
 * @param {string} name - Checkbox input name.
 * @param {boolean} checked - Whether the toggle should be on.
 */
Cypress.Commands.add('setConnectionFormToggle', (connectionType, name, checked = true) => {
  const input = cy.get(`#${connectionType}-connections input[name="${name}"]`);
  if (checked) {
    input.check({ force: true });
  } else {
    input.uncheck({ force: true });
  }
});
