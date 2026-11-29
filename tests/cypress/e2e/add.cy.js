/** Selectors used throughout the Add Series page tests */
const INTERFACE_DROPDOWN = '#series-search [data-value="interface_id"]';
const LIBRARIES_DROPDOWN = '#libraries-dropdown';
const TEMPLATES_DROPDOWN = '#templates-dropdown';
const SERIES_RESULTS = '#search-results';
const BLUEPRINT_RESULTS = '#all-blueprint-results';
const BLUEPRINT_CARD = `${BLUEPRINT_RESULTS} .ui.raised.blueprint.card`;

/**
 * Select the Connection to search, enter the query, and start the search.
 * @param {string} connection - Name of the Connection to search.
 * @param {string} query - Series name to search for.
 */
const searchSeries = (connection, query) => {
  cy.selectDropdownItems(INTERFACE_DROPDOWN, connection);
  cy.get('#search-query').clear().type(query);
  cy.get('#startSearch').click();
};

/**
 * Filter by the given name and browse Blueprints, waiting for the (live)
 * Blueprint cards to be shown.
 * @param {string} [name] - Optional name to filter the Blueprints by.
 */
const browseBlueprints = (name) => {
  if (name) {
    cy.get('#blueprint-filter').clear().type(name);
  }
  cy.get('[data-action="browse-blueprints"]').click();
  cy.get(BLUEPRINT_RESULTS).should('be.visible');
  cy.get(BLUEPRINT_CARD).should('have.length.at.least', 1);
};

describe('Add Series Page', () => {
  beforeEach(() => {
    // Reset database and create test connections
    cy.resetDatabase();
    cy.createEmbyConnection(true);
    cy.createJellyfinConnection(true);
    cy.createPlexConnection(true);
    cy.createSonarrConnection(true);
    cy.createTMDbConnection(true);
    cy.createTVDbConnection(true);

    // Create some test templates (request directly; no page to reload yet)
    cy.request('POST', '/api/v2/templates/template/new', {
      'name': 'Test Template 1',
      'card_type': 'standard',
    });
    cy.request('POST', '/api/v2/templates/template/new', {
      'name': 'Test Template 2',
      'card_type': 'anime',
    });

    // Visit the add series page, wait for dropdowns to initialize
    cy.visitAddPage();
  });

  describe('Page Structure and Navigation', () => {
    it('should display the correct page title and sections', () => {
      cy.get('.settings-panel-header').should('contain', 'Browse Series');
      cy.get('.settings-panel-header').should('contain', 'Browse Blueprints');
      cy.get('#series-search').should('be.visible');
      cy.get('#blueprint-search').should('be.visible');
    });

    it('should show help information for both sections', () => {
      // Series help
      cy.get('#series-search .ui.info.message')
        .should('be.visible')
        .and('contain', 'Search Series')
        .and('contain', 'Configure Settings');

      // Blueprint help
      cy.get('#blueprint-search .ui.info.message')
        .should('be.visible')
        .and('contain', 'Browse')
        .and('contain', 'Import');
    });
  });

  describe('Series Search Functionality', () => {
    it('should have all required form fields', () => {
      // Search query field
      cy.get('#search-query')
        .should('be.visible')
        .and('have.attr', 'placeholder', 'Series Name')
        .and('have.attr', 'autofocus');

      // Connection, Libraries, and Templates dropdowns
      cy.get(INTERFACE_DROPDOWN).should('be.visible');
      cy.get(LIBRARIES_DROPDOWN).should('be.visible');
      cy.get(TEMPLATES_DROPDOWN).should('be.visible');
    });

    it('should populate connection dropdown with available connections', () => {
      cy.get(INTERFACE_DROPDOWN).click();
      cy.get(`${INTERFACE_DROPDOWN} > .menu`).should('be.visible');

      // One item for each connection created in beforeEach
      cy.get(`${INTERFACE_DROPDOWN} > .menu > .item`).should('have.length', 6);
      ['Emby', 'Jellyfin', 'Plex', 'Sonarr', 'TMDb', 'TVDb'].forEach((name) => {
        cy.get(`${INTERFACE_DROPDOWN} > .menu > .item`).contains(name);
      });
    });

    it('should populate libraries dropdown', () => {
      cy.get(LIBRARIES_DROPDOWN).click();
      cy.get(`${LIBRARIES_DROPDOWN} > .menu`).should('be.visible');

      // Emby, Jellyfin, and Plex each have the three testing libraries
      cy.get(`${LIBRARIES_DROPDOWN} > .menu > .item`).should('have.length.at.least', 9);
      ['Anime', 'TV', 'TV 4K', 'Emby', 'Jellyfin', 'Plex'].forEach((text) => {
        cy.get(`${LIBRARIES_DROPDOWN} > .menu > .item`).contains(text);
      });
    });

    it('should populate templates dropdown', () => {
      cy.get(TEMPLATES_DROPDOWN).click();
      cy.get(`${TEMPLATES_DROPDOWN} > .menu`).should('be.visible');
      cy.get(`${TEMPLATES_DROPDOWN} > .menu > .item`).should('have.length', 2);
      cy.get(`${TEMPLATES_DROPDOWN} > .menu > .item`).contains('Test Template 1');
      cy.get(`${TEMPLATES_DROPDOWN} > .menu > .item`).contains('Test Template 2');
    });

    it('should have search and show missing buttons', () => {
      cy.get('#startSearch')
        .should('be.visible')
        .and('contain', 'Search Series')
        .and('have.class', 'primary');

      cy.contains('#series-search button', 'Show Missing')
        .should('be.visible')
        .and('have.class', 'red');
    });

    it('should show search results section when searching', () => {
      cy.get(SERIES_RESULTS).should('not.be.visible');
      searchSeries('Sonarr', 'Test Series');
      cy.get(SERIES_RESULTS).should('be.visible');
    });
  });

  describe('Blueprint Search Functionality', () => {
    it('should have blueprint filter form fields', () => {
      // Filter by name
      cy.get('#blueprint-filter')
        .scrollIntoView()
        .should('be.visible')
        .and('have.attr', 'placeholder', 'Series Name');

      // Sort order dropdown, defaulting to date
      // Fomantic replaces the <select> with a styled dropdown, so it is not
      // itself visible; check the value and that the options exist
      cy.get('#blueprint-sort').should('have.value', 'date');
      cy.get('#blueprint-sort option[value="name"]').should('exist');

      // Checkboxes
      cy.get('[data-value="include_missing_series"] input[type="checkbox"]').should('exist');
      cy.get('[data-value="included_imported"] input[type="checkbox"]').should('exist');
    });

    it('should have browse blueprints button', () => {
      cy.get('[data-action="browse-blueprints"]')
        .scrollIntoView()
        .should('be.visible')
        .and('contain', 'Browse Blueprints')
        .and('have.class', 'green');
    });

    it('should show blueprint results when browsing', () => {
      browseBlueprints();
    });

    it('should show pagination when there are many results', () => {
      browseBlueprints();

      // Pagination should be visible and have page links
      cy.get('#blueprint-pagination').scrollIntoView().should('be.visible');
      cy.get('#blueprint-pagination .item').should('have.length.at.least', 1);
    });
  });

  describe('Form Interactions and Validation', () => {
    it('should allow selecting multiple libraries', () => {
      cy.selectDropdownItems(LIBRARIES_DROPDOWN, ['Anime', 'TV 4K']);

      // Should have two selected libraries
      cy.get(`${LIBRARIES_DROPDOWN} a.label`).should('have.length', 2);
    });

    it('should allow selecting multiple templates', () => {
      cy.selectDropdownItems(
        TEMPLATES_DROPDOWN, ['Test Template 1', 'Test Template 2']
      );

      // Should have two selected templates
      cy.get(`${TEMPLATES_DROPDOWN} a.label`).should('have.length', 2);
    });

    it('should allow removing a selected library', () => {
      cy.selectDropdownItems(LIBRARIES_DROPDOWN, ['Anime', 'TV 4K']);
      cy.get(`${LIBRARIES_DROPDOWN} a.label`).should('have.length', 2);

      // Click the delete icon of the first selected label
      cy.get(`${LIBRARIES_DROPDOWN} a.label`).first().find('i.delete.icon').click();
      cy.get(`${LIBRARIES_DROPDOWN} a.label`).should('have.length', 1);
    });
  });

  describe('Search Results Display', () => {
    it('should show search results with proper structure', () => {
      searchSeries('Sonarr', 'Test Series');

      // Results should be visible
      cy.get(SERIES_RESULTS).should('be.visible');

      // Validate dummy results
      cy.get(`${SERIES_RESULTS} .ui.card`).should('have.length', 2);
      cy.get(`${SERIES_RESULTS} .ui.card .image img`).should('have.length', 2);
      cy.get(`${SERIES_RESULTS} .ui.card .image img`).first()
        .should('have.attr', 'src').and('include', '/public/styles/art.jpg');
      cy.get(`${SERIES_RESULTS} .ui.card .image img`).last()
        .should('have.attr', 'src').and('include', '/public/styles/unique.jpg');
      cy.get(`${SERIES_RESULTS} .ui.card .content .header`)
        .should('have.length', 2)
        .and('contain', 'Test Series 1')
        .and('contain', 'Test Series 2');
    });

    it('should show blueprint results with proper structure', () => {
      browseBlueprints();

      cy.get(BLUEPRINT_RESULTS)
        .should('have.class', 'ui')
        .and('have.class', 'three')
        .and('have.class', 'stackable')
        .and('have.class', 'raised')
        .and('have.class', 'cards');
    });
  });

  describe('Error States and Edge Cases', () => {
    it('should show warning when no connections are available', () => {
      // Reset to remove connections
      cy.resetDatabase();
      cy.visit('/add');

      // Should show warning message
      cy.get('.ui.warning.message')
        .should('be.visible')
        .and('contain', 'No Connections Available')
        .and('contain', 'Please add a Connection');

      // Should link to connections page
      cy.get('.ui.warning.message a[href="/connections"]')
        .should('exist')
        .and('contain', 'Connections');

      // Search form should not be present
      cy.get('#search-query').should('not.exist');
    });

    it('should handle empty search queries', () => {
      cy.intercept('GET', '/api/v2/series/lookup*').as('lookup');

      // Select a connection
      cy.selectDropdownItems(INTERFACE_DROPDOWN, 'Sonarr');

      // Try to search with empty query
      cy.get('#startSearch').click();

      // No results are shown, and no API request is made
      cy.get(SERIES_RESULTS).should('not.be.visible');
      cy.get('@lookup.all').should('have.length', 0);
    });
  });

  describe('Responsive Design and Accessibility', () => {
    it('should have proper form labels and help text', () => {
      // Check labels
      cy.get('label[for="search-query"]').should('contain', 'Series Name');
      cy.get('label[for="libraries-dropdown"]').should('contain', 'Libraries');
      cy.get('label[for="templates-dropdown"]').should('contain', 'Templates');
      cy.get('label[for="blueprint-filter"]').should('contain', 'Filter by Name');
      cy.get('label[for="blueprint-sort"]').should('contain', 'Sort Order');

      // Check help text
      cy.get(LIBRARIES_DROPDOWN).parent().find('.help').should('contain', 'Select which Libraries');
      cy.get(TEMPLATES_DROPDOWN).parent().find('.help').should('contain', 'Select which Templates');
      cy.get('[data-value="include_missing_series"]').find('.help').should('contain', 'Exclude Blueprints');
      cy.get('[data-value="included_imported"]').find('.help').should('contain', 'Include Blueprints');
    });

    it('should have proper button types and icons', () => {
      // Search button
      cy.get('#startSearch').should('have.attr', 'type', 'button');
      cy.get('#startSearch i.search.icon').should('exist');

      // Show missing button
      cy.contains('#series-search button', 'Show Missing')
        .should('have.attr', 'type', 'button')
        .find('i.exclamation.triangle.icon').should('exist');

      // Browse blueprints button
      cy.get('[data-action="browse-blueprints"]')
        .should('have.attr', 'type', 'button')
        .find('i.sitemap.icon').should('exist');
    });
  });

  describe('Blueprint Interactions', () => {
    it('should show blueprint actions popup when ellipsis is clicked', () => {
      browseBlueprints();

      // Click the ellipsis icon on the first card
      cy.get(BLUEPRINT_CARD).first().find('[data-action="actions"]').click();

      // Actions popup should be visible
      cy.get('[data-label="actions-popup"]').filter(':visible')
        .should('have.length', 1)
        .and('contain', 'Import')
        .and('contain', 'Hide')
        .and('contain', 'Filter Series');
    });

    it('should allow filtering blueprints by creator', () => {
      // Test the by:username filter functionality mentioned in help
      cy.get('#blueprint-filter').type('by:CollinHeist');
      cy.get('#blueprint-filter').should('have.value', 'by:CollinHeist');
      browseBlueprints();

      // Every Blueprint card should be by the creator
      cy.get(`${BLUEPRINT_CARD} .content .meta [data-value="creator"]`)
        .each(($creator) => expect($creator.text()).to.contain('CollinHeist'));
    });

    it('should show blueprint sets when available', () => {
      browseBlueprints('Legend of the Galactic Heroes');

      // Find CollinHeist's Blueprint, which is associated with a Set
      cy.get(BLUEPRINT_CARD)
        .filter(':contains("CollinHeist")')
        .first()
        .find('[data-label="set-count"]')
        .click();

      // Sets should be visible, 2 Blueprints in this one
      cy.get('#blueprint-sets').should('be.visible');
      cy.get('#blueprint-sets .ui.raised.blueprint.card').should('have.length', 2);
      cy.get('#blueprint-sets .ui.raised.blueprint.card .content .header')
        .should('contain', 'Legend of the Galactic Heroes');
    });
  });

  describe('Search and Series Addition', () => {
    it('should search and properly display results', () => {
      // Search for "Mr. Robot", this is hard-coded in the backend
      searchSeries('TMDb', 'Mr. Robot');

      // Should display exactly 2 results
      cy.get(SERIES_RESULTS).should('be.visible');
      cy.get(`${SERIES_RESULTS} .ui.card`).should('have.length', 2);

      // First result should be the main series
      cy.get(`${SERIES_RESULTS} .ui.card`).first().within(() => {
        cy.get('.header').should('contain', 'Mr. Robot');
        cy.get('.meta')
          .should('contain', '2015')
          .and('contain', 'Ended')
          .and('contain', 'tmdb:62560')
          .and('contain', 'tvdb:289590')
          .and('contain', 'imdb:tt4158110');
        cy.get('.description p')
          .should('contain', 'A contemporary and culturally resonant')
          .and('contain', 'bring down corporate America.');
        cy.get('.image img').should('have.attr', 'src')
          .and('include', 'https://image.tmdb.org/t/p/original/kv1nRqgebSsREnd7vdC2pSGjpLo.jpg');
      });

      // Second (last) result should be the after show
      cy.get(`${SERIES_RESULTS} .ui.card`).last().within(() => {
        cy.get('.header').should('contain', 'Mr. Robot Digital After Show');
        cy.get('.meta')
          .should('contain', '2016')
          .and('contain', 'Ongoing')
          .and('contain', 'tmdb:67088')
          .and('contain', 'tvdb:338622')
          .and('contain', 'imdb:tt6137444');
        cy.get('.description p')
          .should('contain', 'A live weekly online series')
          .and('contain', 'artistic and technological perspective.');
        cy.get('.image img').should('have.attr', 'src')
          .and('include', 'https://image.tmdb.org/t/p/original/1BS8oN0AbWnOWOPLv49gfwrrpO2.jpg');
      });
    });

    it('should add a series by clicking the card', () => {
      cy.intercept('POST', '/api/v2/series/new').as('addSeries');

      // Select some libraries and templates
      cy.selectDropdownItems(LIBRARIES_DROPDOWN, ['TV 4K', 'Anime']);
      cy.selectDropdownItems(
        TEMPLATES_DROPDOWN, ['Test Template 1', 'Test Template 2']
      );

      // Search for Mr. Robot, click the first card
      searchSeries('TMDb', 'Mr. Robot');
      cy.get(`${SERIES_RESULTS} .ui.card`).first().should('be.visible').click();

      // Series should be created, and card should then be disabled
      cy.wait('@addSeries').its('response.statusCode').should('eq', 200);
      cy.get(`${SERIES_RESULTS} .ui.card`).first().should('have.class', 'disabled');
    });

    it('should handle adding a series that already exists', () => {
      cy.intercept('POST', '/api/v2/series/new').as('addSeries');

      // First, add the series
      cy.selectDropdownItems(LIBRARIES_DROPDOWN, 'TV');
      cy.selectDropdownItems(TEMPLATES_DROPDOWN, 'Test Template 1');
      searchSeries('TMDb', 'Mr. Robot');
      cy.get(`${SERIES_RESULTS} .ui.card`).first().should('be.visible').click();

      // Wait for the series to actually be created before searching again
      cy.wait('@addSeries').its('response.statusCode').should('eq', 200);

      // Now search again for the same series
      searchSeries('TMDb', 'Mr. Robot');

      // First result should be disabled, second should be enabled
      cy.get(`${SERIES_RESULTS} .ui.card`).should('have.length', 2);
      cy.get(`${SERIES_RESULTS} .ui.card`).first().should('have.class', 'disabled');
      cy.get(`${SERIES_RESULTS} .ui.card`).last().should('not.have.class', 'disabled');
    });

    it('should add a series and verify library/template assignments work', () => {
      cy.intercept('POST', '/api/v2/series/new').as('createSeries');

      // Select specific libraries and templates
      cy.selectDropdownItems(LIBRARIES_DROPDOWN, ['TV 4K', 'Anime']);
      cy.selectDropdownItems(
        TEMPLATES_DROPDOWN, ['Test Template 2', 'Test Template 1']
      );

      // Search for a series, click the first result to add it
      searchSeries('TMDb', 'Mr. Robot');
      cy.get(SERIES_RESULTS).should('be.visible');
      cy.get(`${SERIES_RESULTS} .ui.card`).first().should('be.visible').click();

      // Wait for series creation
      cy.wait('@createSeries').then((interception) => {
        expect(interception.response.statusCode).to.eq(200);

        const seriesId = interception.response.body.id;
        expect(seriesId).to.exist;

        // Navigate to the series page to verify assignments
        cy.visit(`/series/${seriesId}`);
        cy.url().should('contain', `/series/${seriesId}`);

        // Check that the selected libraries are assigned
        cy.get('.series-tab-pane[data-tab="options"] .dropdown[data-value="libraries"]')
          .should('contain', 'TV 4K')
          .and('contain', 'Anime');

        // Check that the selected templates are assigned, in order
        cy.get('#series-tabs-menu .item[data-tab="card-config"]').click();
        cy.get('.series-tab-pane[data-tab="card-config"] .dropdown[data-value="template_ids"] a.label')
          .should('have.length', 2)
          .first().should('contain', 'Test Template 2');
        cy.get('.series-tab-pane[data-tab="card-config"] .dropdown[data-value="template_ids"] a.label')
          .last().should('contain', 'Test Template 1');
      });
    });
  });

  describe('Blueprint Functionality', () => {
    it('should import a blueprint successfully', () => {
      cy.intercept('POST', '/api/v2/blueprints/import/blueprint/*').as('importBlueprint');
      browseBlueprints('Mr. Robot');

      // Get first Blueprint, import it
      cy.get(BLUEPRINT_CARD).first().within(() => {
        cy.get('[data-action="actions"]').click();
        cy.get('[data-label="actions-popup"]').contains('Import').click();
      });

      // Wait for import to complete
      cy.wait('@importBlueprint').its('response.statusCode').should('eq', 201);

      // Search for the Series and navigate to the page
      cy.get('#search-bar input').type('Mr. Robot');
      cy.get('#search-bar .results').should('be.visible');
      cy.get('#search-bar .results .result').first().click();

      cy.url().should('contain', Cypress.config('baseUrl') + '/series/');
    });

    it('should hide a blueprint and verify it is removed', () => {
      cy.intercept('PUT', '/api/v2/blueprints/blacklist/*').as('hideBlueprint');
      browseBlueprints('Mr. Robot');

      // Get the count of blueprints before hiding
      cy.get(BLUEPRINT_CARD).its('length').then((initialCount) => {
        // Click the ellipsis icon on the first card and hide it
        cy.get(BLUEPRINT_CARD).first().within(() => {
          cy.get('[data-action="actions"]').click();
          cy.get('[data-label="actions-popup"]').contains('Hide').click();
        });

        // Wait for hide API call to complete
        cy.wait('@hideBlueprint').its('response.statusCode').should('eq', 200);

        // Verify the blueprint is removed from the page
        cy.get(BLUEPRINT_CARD).should('have.length', initialCount - 1);

        // Reload the page, and browse again
        cy.visitAddPage();
        cy.get('#blueprint-filter').clear().type('Mr. Robot');
        cy.get('[data-action="browse-blueprints"]').click();
        cy.get(BLUEPRINT_RESULTS).should('be.visible');

        // Verify the hidden blueprint is still not visible after reload
        cy.get(BLUEPRINT_CARD).should('have.length', initialCount - 1);
      });
    });
  });
});
