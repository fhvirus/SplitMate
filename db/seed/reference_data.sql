-- Reference data loaded on first start: currencies (ISO 4217) and expense categories.
-- Exchange rates are loaded separately by db/seed/load_rates.py (TODO: real ECB history).

INSERT INTO currencies (code, name, minor_unit) VALUES
    ('TWD', 'New Taiwan Dollar', 2),
    ('USD', 'US Dollar', 2),
    ('EUR', 'Euro', 2),
    ('JPY', 'Japanese Yen', 0),
    ('KRW', 'South Korean Won', 0),
    ('HKD', 'Hong Kong Dollar', 2),
    ('CNY', 'Chinese Yuan', 2),
    ('GBP', 'Pound Sterling', 2),
    ('SGD', 'Singapore Dollar', 2),
    ('THB', 'Thai Baht', 2),
    ('AUD', 'Australian Dollar', 2),
    ('CAD', 'Canadian Dollar', 2);

INSERT INTO categories (name) VALUES
    ('Food'), ('Drinks'), ('Groceries'), ('Transport'), ('Lodging'),
    ('Tickets'), ('Shopping'), ('Rent'), ('Utilities'), ('Entertainment'),
    ('Gifts'), ('Other');
